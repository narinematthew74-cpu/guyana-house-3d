import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // three.js is imperative: R3F components configure the renderer, camera and
  // lights by mutating the objects useThree() returns (tone-mapping exposure,
  // shadow-map refresh, walk-mode camera). That is the documented R3F pattern,
  // but the React Compiler's immutability rule assumes hook values are
  // immutable React state. Turn that one rule off only for the files that
  // drive three.js objects this way.
  {
    files: ["src/components/HouseViewer.tsx", "src/components/Lighting.tsx", "src/components/WalkControls.tsx", "src/components/ResearchComparison.tsx"],
    rules: { "react-hooks/immutability": "off" },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    ".next-research/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    "src-tauri/runtime/**",
    "src-tauri/target/**",
    "src-tauri/gen/**",
  ]),
]);

export default eslintConfig;
