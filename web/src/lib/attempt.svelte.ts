import { errorMessage } from './api';

type Describe = (error: unknown) => string;

export function createAttempt(describe: Describe = errorMessage) {
  let failure = $state('');

  async function run(action: () => Promise<void>): Promise<boolean> {
    try {
      await action();
    } catch (error) {
      failure = describe(error);
      return false;
    }
    failure = '';
    return true;
  }

  return {
    get failure() {
      return failure;
    },
    run,
  };
}

export type Attempt = ReturnType<typeof createAttempt>;
