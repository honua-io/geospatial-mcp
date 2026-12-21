import { verifyIngestPublishProof } from "../ingest-publish-validation.mjs";
import { registerRenderBridgeTests } from "./render-bridge-validation-harness.mjs";

registerRenderBridgeTests({
  name: "ingest-publish",
  moduleFile: "ingest-publish-validation.mjs",
  tamperFile: "mcp_ingest_publish_validation.mjs",
  verifyProof: verifyIngestPublishProof,
  verifierName: "verifyIngestPublishProof",
  scenariosName: "ingestPublishScenarios",
  operation: "tools/call:ingest_dataset",
  ownedDeps: [
    "mcp_ingest_publish_validation.mjs",
    "mcp_ingest_publish_validation.py",
    "mcp_ingest_publish_state.py",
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
