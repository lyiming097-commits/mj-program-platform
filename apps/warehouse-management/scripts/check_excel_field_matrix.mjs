import {readFileSync, existsSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {resolve, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {SCREENSHOT_FIELD_MAP} from '../frontend/src/data/finance/screenshotFields.js';

const app=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const matrix=JSON.parse(readFileSync(resolve(app,'docs/excel-fields/matrix.json'),'utf8'));
const rows=[2,3,3,5,7,7,8,9,9,11,12,13,13,14,14,15,15,16,16,18,18,19,19,20,20,21,22,22,24,25,25,26,27,27,28,28];
if(matrix.screenshots.length!==36)throw new Error('Expected all 36 workbook images');
let fields=0;
for(const [index,screen] of matrix.screenshots.entries()){
  if(screen.image!==index+1||screen.row!==rows[index])throw new Error(`Wrong image anchor: ${screen.image}`);
  if(!screen.verification?.mapping||!screen.verification?.evidence||!screen.verification?.visual)throw new Error(`Missing evidence status: ${screen.image}`);
  for(const group of screen.groups){
    if(!group.position||!group.fields.length)throw new Error('An image region is empty');
    for(const [position,field] of group.fields.entries()){
      fields++;
      const contract=matrix.contracts[field.key];
      if(!field.label||field.order!==position+1||!contract)throw new Error(`Missing field contract: ${screen.image}:${field.key}`);
      if(!contract.source||!contract.type||!contract.edit||!['line','document'].includes(contract.scope))throw new Error(`Incomplete contract: ${field.key}`);
      const runtime=SCREENSHOT_FIELD_MAP.get(field.key);
      if(runtime&&(runtime.scope!==contract.scope||runtime.type!==contract.type))throw new Error(`Runtime contract differs: ${field.key}`);
      for(const key of ['filter','sort','csv'])if(typeof contract[key]!=='boolean')throw new Error(`Invalid ${key}: ${field.key}`);
    }
  }
}
const workbook=resolve(app,'../../',matrix.workbook);
if(existsSync(workbook)){
  const hash=createHash('sha256').update(readFileSync(workbook)).digest('hex');
  if(hash!==matrix.sha256)throw new Error('Workbook changed; recheck image anchors and field transcription');
}else console.log('Workbook absent: structural matrix checks only; original-image hash not verified.');
console.log(`Excel matrix covers ${matrix.screenshots.length} images and ${fields} identifiable field positions; runtime snapshot types agree.`);
