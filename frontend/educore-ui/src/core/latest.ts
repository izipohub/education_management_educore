/**
 * Only the newest load counts: a list that reloads on each keystroke or filter change can get an older, slower
 * answer after a newer one. Take a turn at the start of each load and pass its requests through only(): an answer
 * to a load that is no longer the newest never arrives, so it cannot overwrite the newer list.
 */
export function useLatest() {
  let last = 0;
  return () => {
    const id = ++last;
    return {
      get current() {
        return id === last;
      },
      only<T>(request: Promise<T>): Promise<T> {
        return new Promise<T>((resolve, reject) => {
          request.then(
            (value) => id === last && resolve(value),
            (error) => id === last && reject(error),
          );
        });
      },
    };
  };
}
