import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    // CloudFront の関数の試験だけを対象にする（Python の試験は pytest が実行する）。
    include: ['tests/**/*.test.js'],
  },
});
