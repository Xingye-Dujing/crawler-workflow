"""The Agent Client Protocol client: newline-delimited JSON-RPC over a child process's stdio.

One implementation serves every runtime that speaks ACP (OpenCode's ``acp``, CodeBuddy's
``--acp``), because ACP is the only thing the two share. Nothing here knows a product verb: it
sends requests, answers the agent's requests, and hands notifications to the caller.

Three transport rules decide the shape:

* the child is a console program started from a server that may have no console, so it is spawned
  with ``core.procs.popen_kwargs()`` and reaped by pid (which takes the node process tree with it);
* stdout carries protocol frames ONLY. A line that is not JSON is a defect of the child; it is kept
  as diagnostics and the loop keeps reading, because one bad line must not kill a live turn;
* reading is a blocking thread, never the request path: a prompt streams for minutes while control
  requests wait on their own ids.
"""

from __future__ import annotations

import collections
import contextlib
import json
import os
import queue
import subprocess
import threading
import time

from core import procs

from ai.errors import AIError

#: A control request (initialize, session/new) is not a model call; it must answer quickly.
CONTROL_TIMEOUT = 30.0
#: How much of the child's stderr is kept for a refusal sentence.
STDERR_LINES = 40


class AcpError(AIError):
    """A failure that arrived as a protocol answer or as a dead child."""

    def __init__(self, key: str, kind: str = 'error', **params):
        super().__init__(key, kind=kind, **params)


class AcpConnection:
    """One child process and the two queues that carry its protocol."""

    def __init__(self, argv: list, cwd: str, env: dict | None = None):
        self.argv = [str(part) for part in argv]
        self.cwd = str(cwd or '')
        self.env = dict(env or {})
        self.proc: subprocess.Popen | None = None
        self.on_request = None
        self._inbox: queue.Queue = queue.Queue()
        self._stderr: collections.deque = collections.deque(maxlen=STDERR_LINES)
        self._next_id = 0
        self._write_lock = threading.Lock()
        self._closed = False

    # ─── lifecycle ───

    def start(self) -> AcpConnection:
        self.proc = subprocess.Popen(
            self.argv,
            cwd=self.cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, **self.env},
            **procs.popen_kwargs(),
        )
        threading.Thread(target=self._read_stdout, name='acp-out', daemon=True).start()
        threading.Thread(target=self._read_stderr, name='acp-err', daemon=True).start()
        return self

    def _read_stdout(self) -> None:
        stream = self.proc.stdout if self.proc is not None else None
        if stream is None:
            return
        while True:
            raw = stream.readline()
            if not raw:
                self._inbox.put({'__eof': True})
                return
            line = raw.decode('utf-8', 'replace').strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                # Not a frame: keep the text for the failure sentence, do not answer a protocol.
                self._stderr.append('stdout: ' + line[:300])
                continue
            if isinstance(message, dict):
                self._inbox.put(message)

    def _read_stderr(self) -> None:
        stream = self.proc.stderr if self.proc is not None else None
        if stream is None:
            return
        for raw in stream:
            line = raw.decode('utf-8', 'replace').rstrip()
            if line:
                self._stderr.append(line)

    def close(self) -> None:
        if self.proc is None or self._closed:
            return
        self._closed = True
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            pass
        # Closing stdin asks the CLI to leave; one that ignores the ask is taken down with its tree.
        procs.reap_process(self.proc.pid)
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.proc.wait(timeout=5)

    # ─── framing ───

    def send(self, payload: dict) -> None:
        if self.proc is None or self.proc.stdin is None or self._closed:
            return
        data = (json.dumps(payload, ensure_ascii=False) + '\n').encode('utf-8')
        with self._write_lock:
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                self._inbox.put({'__eof': True})

    def send_request(self, method: str, params: dict) -> int:
        with self._write_lock:
            self._next_id += 1
            request_id = self._next_id
        self.send({'jsonrpc': '2.0', 'id': request_id, 'method': method, 'params': params})
        return request_id

    def notify(self, method: str, params: dict | None = None) -> None:
        payload = {'jsonrpc': '2.0', 'method': method}
        if params is not None:
            payload['params'] = params
        self.send(payload)

    def respond(self, request_id, result: dict) -> None:
        self.send({'jsonrpc': '2.0', 'id': request_id, 'result': result})

    def respond_error(self, request_id, code: int, message: str) -> None:
        self.send({'jsonrpc': '2.0', 'id': request_id, 'error': {'code': int(code), 'message': str(message)}})

    def stderr_tail(self, lines: int = 6) -> str:
        return ' | '.join(list(self._stderr)[-lines:])[:600]

    # ─── reading ───

    def next_message(self, timeout: float) -> dict | None:
        """One inbound message, or ``None`` when an agent request was answered on the way."""
        try:
            message = self._inbox.get(timeout=max(0.02, float(timeout)))
        except queue.Empty:
            return None
        if message.get('__eof'):
            raise AcpError('ai.runtimeExited', kind='network', detail=self.stderr_tail())
        if message.get('method') and message.get('id') is not None:
            self._answer(message)
            return None
        return message

    def _answer(self, message: dict) -> None:
        handler = self.on_request
        if handler is None:
            self.respond_error(message.get('id'), -32601, f'{message.get("method")} not supported')
            return
        try:
            result = handler(str(message.get('method') or ''), message.get('params') or {})
        except AcpError as exc:
            self.respond_error(message.get('id'), -32603, exc.localized())
            return
        except Exception as exc:  # one bad handler must not kill the reader
            self.respond_error(message.get('id'), -32603, str(exc)[:300])
            return
        self.respond(message.get('id'), result if isinstance(result, dict) else {})

    def call(self, method: str, params: dict, timeout: float = CONTROL_TIMEOUT) -> dict:
        """One request/answer pair, with notifications dropped (a control call has nothing to show)."""
        request_id = self.send_request(method, params)
        return self.wait(request_id, timeout)

    def wait(self, request_id: int, timeout: float) -> dict:
        deadline = time.monotonic() + float(timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AcpError('ai.runtimeTimeout', kind='network', detail=self.stderr_tail(4))
            message = self.next_message(remaining)
            if message is None:
                continue
            if message.get('id') == request_id and ('result' in message or 'error' in message):
                return self.result_of(message)

    @staticmethod
    def result_of(message: dict) -> dict:
        error = message.get('error')
        if isinstance(error, dict):
            data = error.get('data') if isinstance(error.get('data'), dict) else {}
            detail = str(error.get('message') or error.get('code') or '')[:400]
            if int(error.get('code') or 0) == -32000 or str(data.get('category') or '') == 'auth':
                raise AcpError('ai.runtimeAuth', kind='auth', detail=detail)
            raise AcpError('ai.runtimeError', kind='error', detail=detail)
        result = message.get('result')
        return result if isinstance(result, dict) else {}

    def stream(self, request_id: int, timeout: float, on_message) -> dict:
        """Feed every non-answer message to ``on_message`` until this request's answer arrives."""
        deadline = time.monotonic() + float(timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AcpError('ai.runtimeTimeout', kind='network', detail=self.stderr_tail(4))
            message = self.next_message(remaining)
            if message is None:
                continue
            if message.get('id') == request_id and ('result' in message or 'error' in message):
                return self.result_of(message)
            on_message(message)
