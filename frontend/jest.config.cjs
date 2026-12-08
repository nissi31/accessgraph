/** Jest runs the React components in a simulated browser (jsdom).
 *  ts-jest compiles TypeScript; it gets CommonJS output because Jest
 *  doesn't load native ES modules by default. */
module.exports = {
  testEnvironment: "jsdom",
  roots: ["<rootDir>/src"],
  transform: {
    "^.+\\.tsx?$": ["ts-jest", { tsconfig: { jsx: "react-jsx", module: "commonjs", esModuleInterop: true } }],
  },
  setupFilesAfterEnv: ["<rootDir>/src/setupTests.ts"],
  // Same constant Vite injects; tests mock fetch, so the value is arbitrary.
  globals: { __API_BASE__: "http://api.test" },
};
