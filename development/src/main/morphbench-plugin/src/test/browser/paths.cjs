'use strict';
const path = require('node:path');
const {version} = require('../../main/web/addon.json');
const archive = 'target/LivingPhysique-Morphbench-' + version + '.zip';

function checkEvidence(output) {
  const root = path.resolve(process.env.LP_EVIDENCE_ROOT || path.join(__dirname, '../../../target/evidence'));
  const rel = path.relative(root, output);
  if (!rel || rel === '..' || rel.startsWith('..' + path.sep) || path.isAbsolute(rel)) {
    throw new Error('Use a subdirectory of LP_EVIDENCE_ROOT or target/evidence');
  }
}
module.exports = {version, archive, checkEvidence};
