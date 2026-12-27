"""Exercise the actual CRA consumers of the scoped domutils overrides."""
from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[2]


class DomutilsCompatibility(unittest.TestCase):
    def test_build_tool_adapters(self):
        # Resolve through each parent so npm hoisting cannot silently change the test target.
        subprocess.run(["node", "-e", r"""
const assert = require("node:assert/strict");
const { createRequire } = require("node:module");
const fromCRA = (...parents) => ["react-scripts/package.json", ...parents]
    .reduce((load, name) => createRequire(load.resolve(name)), require);

async function check() {
    // Both SVGO generations supply their own selector adapters.
    const svg = '<svg xmlns="http://www.w3.org/2000/svg"><style>.ice{fill:#ff0000}</style>' +
        '<path class="ice" d="M2 3h7v10H2z"/></svg>';
    const SVGO = fromCRA("@svgr/webpack", "@svgr/plugin-svgo")("svgo");
    const optimized = await new SVGO().optimize(svg);
    assert.match(optimized.data, /<path[^>]+fill="(?:red|#f00)"/);

    const cssnano = fromCRA("css-minimizer-webpack-plugin")("cssnano");
    const css = '.icon{background-image:url("data:image/svg+xml,' + encodeURIComponent(svg) + '")}';
    const result = await fromCRA()("postcss")([cssnano()]).process(css, { from: undefined });
    assert.match(decodeURIComponent(result.css), /<path[^>]+fill[:=]['"]?(?:red|#f00)/);

    // RenderKid uses the default adapter. An incompatible isTag breaks error rendering.
    const PrettyError = fromCRA("html-webpack-plugin")("pretty-error");
    assert.match(new PrettyError().render(new Error("template-error")), /template-error/);
    const load = fromCRA("html-webpack-plugin", "pretty-error", "renderkid");
    const html = load("htmlparser2");
    const doc = html.parseDocument('<main><p class="ice">A &amp; B</p><p>C</p></main>');
    const match = load("css-select").selectOne("main:has(.ice) > p.ice", doc.children);
    assert.equal(html.DomUtils.getText(match), "A & B");
}
check().catch(error => { console.error(error); process.exitCode = 1; });
"""], cwd=ROOT, check=True, timeout=120)
