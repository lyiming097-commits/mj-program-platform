import test from 'node:test';
import assert from 'node:assert/strict';
import { ROAD_WATER, BRIDGE_TOLL, AIR, otherTaxCompatibilityError, initializeAirConfirmations } from './otherInvoiceTax.js';
import { reconcileInvoiceTax, markInvoiceTaxManual, travelTaxRulesCompatibilityError } from './railInvoiceTax.js';
import { evaluateInvoiceDeduction } from './invoiceTax.js';
import { mergeInvoiceRecognition } from './invoiceRecognition.js';
const item = (type='增值税专用发票', gross=106, other={ rate:'6',rateSource:'printed' }) => ({ invoiceType:type, invoiceAmount:gross, taxAmount:'',amountWithoutTax:'', category:'住宿费',invoiceNo:'ISOLATED-OTHER',buyerName:'测试公司',invoiceTaxMeta:{otherTax:{invoiceType:type,...other}} });
const deduction = value => evaluateInvoiceDeduction(value,{company:'测试公司'});
test('actual printed rate, cents, exemptions and calculation ownership',()=>{
  for (const [rate,gross,tax] of [['13',113,13],['9',109,9],['6',106,6],['5',105,5],['3',103,3],['2',102,2],['1.5',101.5,1.5],['1',101,1],['0',100,0],['exempt',100,0],['non_taxable',100,0],['6',19,1.08]]) {
    const result=reconcileInvoiceTax(item('增值税专用发票',gross,{rate,rateSource:'printed'}));
    assert.equal(result.taxAmount,tax);assert.equal(result.amountWithoutTax,Math.round((gross-tax)*100)/100);
    assert.deepEqual(reconcileInvoiceTax(result),result);
  }
  const first=reconcileInvoiceTax(item());
  assert.equal(reconcileInvoiceTax({...first,invoiceAmount:212}).taxAmount,12);
  assert.equal(reconcileInvoiceTax({...first,invoiceType:'其他票据'}).taxAmount,'');
  assert.equal(reconcileInvoiceTax({...first,invoiceTaxMeta:{...first.invoiceTaxMeta,otherTax:{...first.invoiceTaxMeta.otherTax,rate:'mixed'}}}).taxAmount,'');
  for (const taxAmount of [0,'']) {
    const manual=markInvoiceTaxManual({...first,taxAmount},'taxAmount');
    assert.equal(reconcileInvoiceTax({...manual,invoiceAmount:212}).taxAmount,taxAmount);
  }
});
test('unknown or mixed rates never come from the expense category; tax and deduction stay separate',()=>{
  for (const rate of ['', 'mixed','88']) assert.equal(reconcileInvoiceTax(item('增值税专用发票',106,{rate,rateSource:'printed'})).taxAmount,'');
  const ordinary=reconcileInvoiceTax(item('增值税电子普通发票'));
  assert.equal(ordinary.taxAmount,6);assert.equal(deduction(ordinary).deductibleTax,0);
  const meal=reconcileInvoiceTax({...item(),category:'餐费'});
  assert.equal(meal.taxAmount,6);assert.equal(deduction(meal).deductibleTax,0);
  const toll=reconcileInvoiceTax(item('通行费电子普通发票',103,{rate:'3',rateSource:'printed'}));
  assert.equal(toll.taxAmount,3);assert.equal(deduction(toll).statusCode,'pending');
  assert.equal(deduction(markInvoiceTaxManual(toll,'taxAmount')).deductibleTax,3);
});
test('road/water tickets require identity, domestic business travel and a valid journey date',()=>{
  const base=item(ROAD_WATER,103,{namedPassengerConfirmed:true,domesticBusinessConfirmed:true});base.invoiceTaxMeta.travelDate='2026-11-13';
  const missing = reconcileInvoiceTax(base);
  assert.equal(missing.taxAmount, '');
  assert.equal(missing.amountWithoutTax, '');
  assert.equal(deduction(missing).deductibleTax, 0);
  const result = reconcileInvoiceTax({ ...base, taxAmount: 3 });
  assert.equal(result.amountWithoutTax, 100);
  assert.equal(deduction(result).deductibleTax, 3);
  for (const field of ['namedPassengerConfirmed','domesticBusinessConfirmed']) {
    const invalid=reconcileInvoiceTax({...result,invoiceTaxMeta:{...result.invoiceTaxMeta,otherTax:{...result.invoiceTaxMeta.otherTax,[field]:false}}});
    assert.equal(invalid.taxAmount, 3);
    assert.equal(deduction(invalid).deductibleTax, 0);
  }
  for (const travelDate of ['', '2026-02-30','2019-03-31']) assert.equal(reconcileInvoiceTax({...base,invoiceTaxMeta:{...base.invoiceTaxMeta,travelDate}}).taxAmount,'');
  assert.equal(deduction({...result,taxAmount:99,amountWithoutTax:4}).deductibleTax,3);
});
test('bridge invoice and airline have distinct bases and mandatory evidence',()=>{
  const bridge = item(BRIDGE_TOLL, 105, { bridgeTollConfirmed: true });
  assert.equal(reconcileInvoiceTax(bridge).taxAmount, '');
  assert.equal(deduction(reconcileInvoiceTax({ ...bridge, taxAmount: 5 })).deductibleTax, 5);
  const historical = { ...bridge, taxAmount: 5, amountWithoutTax: 100,
    invoiceTaxMeta: { ...bridge.invoiceTaxMeta, taxSource: 'bridge_toll_formula', netSource: 'bridge_toll_formula' } };
  assert.deepEqual([reconcileInvoiceTax(historical).taxAmount, reconcileInvoiceTax(historical).amountWithoutTax], [5, 100]);
  const air = { ...item(AIR, 470, { airTaxableNet: '385.32', airNonTaxable: '50', airElectronicConfirmed: true, domesticBusinessConfirmed: true, rate: '9', rateSource: 'printed' }), category: '飞机' };
  const result=reconcileInvoiceTax(air);assert.equal(result.taxAmount,34.68);assert.equal(result.amountWithoutTax,435.32);assert.equal(deduction(result).deductibleTax,34.68);
  for (const changes of [{airTaxableNet:'470'},{airNonTaxable:''},{airElectronicConfirmed:false},{domesticBusinessConfirmed:false},{rate:'0'}]) assert.equal(reconcileInvoiceTax({...air,invoiceTaxMeta:{otherTax:{...air.invoiceTaxMeta.otherTax,...changes}}}).taxAmount,'');
  assert.equal(reconcileInvoiceTax({...air,invoiceAmount:500}).taxAmount,'');
  assert.equal(reconcileInvoiceTax({ ...air, category: '住宿' }).taxAmount, '');
  assert.equal(reconcileInvoiceTax({ ...air, category: '住宿', calculationCategory: '飞机' }).taxAmount, 34.68);
});
test('checked air confirmations do not mask a recognition block or report unchecked conditions',()=>{
  const air={...item(AIR,790,{airElectronicConfirmed:true,domesticBusinessConfirmed:true}),taxAmount:61.1,amountWithoutTax:728.9};
  assert.equal(deduction(air).deductibleTax,61.1);
  const blocked=deduction({...air,invoiceTaxMeta:{...air.invoiceTaxMeta,formulaBlocked:true}});
  assert.equal(blocked.statusCode,'pending');assert.equal(blocked.deductibleTax,0);
  assert.match(blocked.reason,/票面识别校验未通过/);
  for(const [field,expected] of [['airElectronicConfirmed',/数电航空电子行程单/],['domesticBusinessConfirmed',/国内公务出行条件/]]) {
    const result=deduction({...air,invoiceTaxMeta:{otherTax:{...air.invoiceTaxMeta.otherTax,[field]:false}}});
    assert.equal(result.statusCode,'pending');assert.match(result.reason,expected);
    assert.doesNotMatch(result.reason,/票面识别校验未通过/);
  }
});
test('OCR retries retain checked rate for the same invoice, discard it for another invoice and preserve manual zero',()=>{
  const original=markInvoiceTaxManual({...item('增值税专用发票',106,{rate:'1',rateSource:'manual'}),taxAmount:0},'taxAmount');
  const recognized={fields:{invoiceNo:original.invoiceNo,invoiceType:original.invoiceType,invoiceAmount:106,taxAmount:6,amountWithoutTax:100,invoiceTaxMeta:{taxSource:'printed',netSource:'printed',otherTax:{invoiceType:original.invoiceType,rate:'6',rateSource:'printed'}}}};
  const same=mergeInvoiceRecognition(original,recognized,{invoiceTaxRules:true});assert.equal(same.invoiceTaxMeta.otherTax.rate,'1');assert.equal(same.taxAmount,0);
  const another=mergeInvoiceRecognition(original,{fields:{...recognized.fields,invoiceNo:'ANOTHER'}},{invoiceTaxRules:true});assert.equal(another.invoiceTaxMeta.otherTax.rate,'6');
});
test('preview blocks saving new fields to an older server and accepts backend v3',()=>{
  assert.match(otherTaxCompatibilityError([item()],2),/仅供预览/);
  assert.equal(otherTaxCompatibilityError([item()],3),'');
  assert.equal(otherTaxCompatibilityError([{invoiceType:'铁路电子客票',invoiceTaxMeta:{taxSource:'rail_electronic_formula'}}],2),'');
  assert.match(otherTaxCompatibilityError([{invoiceType:ROAD_WATER}],2),/仅供预览/);
  const bridge = item(BRIDGE_TOLL, 105, { bridgeTollConfirmed: true });
  assert.match(travelTaxRulesCompatibilityError([bridge], 3), /配套后端/);
  assert.equal(travelTaxRulesCompatibilityError([bridge], 4), '');
  assert.equal(travelTaxRulesCompatibilityError([{ ...bridge, taxAmount: 5 }], 3), '');
});

const airRecognition = () => ({status:'partial',fields:{invoiceNo:'AIR-DEFAULT-NEW',invoiceType:AIR,invoiceAmount:790,
  invoiceTaxMeta:{otherTax:{invoiceType:AIR,airElectronicConfirmed:false,domesticBusinessConfirmed:false,
    airTaxableNet:'678.90',airNonTaxable:'50.00',rate:'9',rateSource:'printed'}}}});
test('new desktop air recognition defaults both confirmations and calculates the screenshot amounts',()=>{
  const result=mergeInvoiceRecognition({category:'飞机',taxAmount:'',amountWithoutTax:''},airRecognition(),{invoiceTaxRules:true});
  assert.equal(result.invoiceTaxMeta.otherTax.airElectronicConfirmed,true);
  assert.equal(result.invoiceTaxMeta.otherTax.domesticBusinessConfirmed,true);
  assert.equal(result.taxAmount,61.10);assert.equal(result.amountWithoutTax,728.90);
  const mobile=mergeInvoiceRecognition({category:'飞机'},airRecognition());
  assert.equal(mobile.invoiceTaxMeta,undefined);assert.equal(mobile.taxAmount,undefined);
});
test('air defaults preserve unchecked choices through normalization, reopening and repeated OCR',()=>{
  const first=mergeInvoiceRecognition({category:'飞机',taxAmount:'',amountWithoutTax:''},airRecognition(),{invoiceTaxRules:true});
  for(const field of ['airElectronicConfirmed','domesticBusinessConfirmed']) {
    const cancelled=reconcileInvoiceTax({...first,invoiceTaxMeta:{...first.invoiceTaxMeta,otherTax:{...first.invoiceTaxMeta.otherTax,[field]:false}}});
    assert.equal(cancelled.taxAmount,'');assert.equal(cancelled.amountWithoutTax,'');
    const reopened=initializeAirConfirmations(JSON.parse(JSON.stringify(cancelled)));
    const retried=mergeInvoiceRecognition(reopened,airRecognition(),{invoiceTaxRules:true});
    const retriedAgain=mergeInvoiceRecognition(retried,airRecognition(),{invoiceTaxRules:true});
    assert.equal(retriedAgain.invoiceTaxMeta.otherTax[field],false);assert.equal(retriedAgain.taxAmount,'');
    const different=airRecognition();different.fields.invoiceNo='AIR-DEFAULT-DIFFERENT';
    const replaced=mergeInvoiceRecognition(retriedAgain,different,{invoiceTaxRules:true});
    assert.equal(replaced.invoiceTaxMeta.otherTax[field],true);assert.equal(replaced.taxAmount,61.1);
  }
});
test('manual air selection initializes once and other receipt types retain their existing rules',()=>{
  const original={invoiceType:AIR,category:'飞机'};
  const initialized=initializeAirConfirmations(original);
  assert.equal(initialized.invoiceTaxMeta.otherTax.airElectronicConfirmed,true);
  assert.equal(initialized.invoiceTaxMeta.otherTax.domesticBusinessConfirmed,true);
  assert.equal(initializeAirConfirmations(initialized),initialized);
  const other=item(ROAD_WATER,103,{domesticBusinessConfirmed:false});
  assert.equal(initializeAirConfirmations(other),other);
  const withoutInvoice={...original,requiresInvoice:false};assert.equal(initializeAirConfirmations(withoutInvoice),withoutInvoice);
  const saved=item(AIR,790,{airElectronicConfirmed:false,domesticBusinessConfirmed:false});
  assert.equal(initializeAirConfirmations(saved),saved);
});
test('default air confirmations retain recognition blocks, conflicting totals and incomplete calculation evidence',()=>{
  for(const change of ['blocked','mismatch','missing']) {
    const response=airRecognition();
    if(change==='blocked')response.fields.invoiceTaxMeta.formulaBlocked=true;
    if(change==='mismatch')response.fields.invoiceAmount=800;
    if(change==='missing')response.fields.invoiceTaxMeta.otherTax.airTaxableNet='';
    const result=mergeInvoiceRecognition({category:'飞机',taxAmount:'',amountWithoutTax:''},response,{invoiceTaxRules:true});
    assert.equal(result.taxAmount,'');assert.equal(result.amountWithoutTax,'');
  }
});
