/* Small, testable pieces of the panel's motion language.
 *
 * The CSS owns the curves; this module owns the one number the waiting indicator is allowed to
 * show. Keeping it pure means the timing rule is exercised without a browser: a sub-two-second
 * wait stays quiet, and a long wait is measured rather than guessed.
 */

export function elapsedLabel(seconds: number): string {
  const value = Number(seconds);
  if (!Number.isFinite(value)) return '';
  const whole = Math.max(0, Math.floor(value));
  if (whole < 2) return '';
  const minutes = Math.floor(whole / 60);
  if (!minutes) return `${whole}s`;
  return `${minutes}:${String(whole % 60).padStart(2, '0')}`;
}
