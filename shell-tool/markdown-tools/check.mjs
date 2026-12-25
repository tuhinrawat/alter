import {readFileSync} from "node:fs";
import {applyFixes} from "markdownlint";
import {lint} from "markdownlint/sync";

const text = readFileSync(0, "utf8");
const findings = lint({
  strings: {document: text},
  noInlineConfig: true,
  config: {
    default: false,
    MD009: true,
    MD031: {list_items: false},
    MD047: !process.argv.includes("--reply"),
    MD051: true,
    MD052: true,
    MD056: true,
  },
}).document;

const fixed = applyFixes(text, findings);
findings.sort((a, b) => a.lineNumber - b.lineNumber);
process.stdout.write(JSON.stringify({
  issues: findings.slice(0, 40).map((finding) => ({
    line: finding.lineNumber,
    rule: finding.ruleNames[0],
    message: finding.errorDetail
      ? `${finding.ruleDescription} (${finding.errorDetail})`
      : finding.ruleDescription,
  })),
  count: findings.length,
  fixable: fixed !== text,
  ...(process.argv.includes("--fix-preview") && fixed !== text ? {fixed} : {}),
}));
