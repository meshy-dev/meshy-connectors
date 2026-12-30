/** How long WorkBuddy may take to answer, so the page never waits in silence. */
const ANSWER_TIMEOUT_MS = 15_000;

/**
 * `answer`, or an error once WorkBuddy has kept the page waiting `ms`.
 *
 * @template T
 * @param {Promise<T>} answer
 * @param {number} [ms]
 * @returns {Promise<T>}
 */
export function answered(answer, ms = ANSWER_TIMEOUT_MS) {
  /** @type {ReturnType<typeof setTimeout>} */
  let timer;
  /** @type {Promise<never>} */
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("WorkBuddy did not answer")), ms);
  });
  return Promise.race([answer, timeout]).finally(() => clearTimeout(timer));
}
