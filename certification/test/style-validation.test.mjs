import { verifyStyleProof } from "../style-validation.mjs";
import { registerRenderBridgeTests } from "./render-bridge-validation-harness.mjs";

registerRenderBridgeTests({
  name: "style",
  moduleFile: "style-validation.mjs",
  tamperFile: "mcp_style_validation.mjs",
  verifyProof: verifyStyleProof,
  verifierName: "verifyStyleProof",
  scenariosName: "styleScenarios",
  operation: "tools/call:get_style",
  ownedDeps: [
    "mcp_style_validation.mjs",
    "mcp_style_validation.py",
    "mcp_style_state.py",
    "mcp_ingest_publish_validation.py",
    "mcp_map_package_validation.py",
    "mcp_render_validation.py",
    "render_png.py",
    "fixture.v1.json",
    "mcp_candidate_wire.mjs",
    "mcp_fixed_client_launcher.mjs",
    "mcp_fixed_sdk_runner.mjs",
    "mcp_fixed_client_manifest.v1.json",
  ],
});
