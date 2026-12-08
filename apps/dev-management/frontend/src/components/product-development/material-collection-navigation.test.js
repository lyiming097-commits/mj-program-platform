import test from 'node:test';
import assert from 'node:assert/strict';
import {readMaterialSelection, materialSelectionUrl} from './material-collection-navigation.js';
import {materialLocationUrl,readMaterialLocation} from './material-file-manager.js';

test('资料夹与默认开发资料的目录、搜索和排序互相隔离',()=>{
  const state={folderId:5,search:'图纸',sort:'updatedAt-desc'};
  const url=materialLocationUrl('https://example.test/dev-management/versions/?x=1','archive:101',state,7);
  assert.deepEqual(readMaterialLocation(url,'archive:101',7),state);
  for(const [product,collection] of [['archive:101',null],['archive:101',8],['custom:101',7]]){
    assert.deepEqual(readMaterialLocation(url,product,collection),{folderId:null,search:'',sort:'name-asc'});
  }
  assert.equal(url.searchParams.get('x'),'1');
});
test('切换资料区清理目录参数并保留产品、自定义树及兼容路径',()=>{
  const href='https://example.test/dev-management/versions/?materialFolder=7&materialSearch=a&materialSort=size-desc&materialCollection=2&x=1#record';
  const next=materialSelectionUrl(href,{source:'custom',productId:501,treeId:6,tab:'production',collectionId:9});
  assert.deepEqual(readMaterialSelection(next),{source:'custom',productId:501,treeId:6,tab:'production',collectionId:9});
  for(const key of ['materialFolder','materialSearch','materialSort'])assert.equal(next.searchParams.has(key),false);
  assert.equal(next.pathname,'/dev-management/versions/');assert.equal(next.hash,'#record');
  const dev=materialSelectionUrl(next,{source:'archive',productId:101,tab:'development',collectionId:9});
  assert.equal(dev.searchParams.get('materialTab'),'development');assert.equal(dev.searchParams.get('materialCollection'),'9');assert.equal(dev.searchParams.has('materialTree'),false);
});
test('资料夹路由拒绝非法产品、非整数和溢出编号',()=>{
  for(const product of ['archive:0','foreign:1','custom:-5','archive:9007199254740992','archive:1x'])assert.equal(readMaterialSelection(`https://example.test/?materialProduct=${product}`),null);
  assert.deepEqual(readMaterialSelection('https://example.test/?materialProduct=archive:1&materialCollection=NaN'),{source:'archive',productId:1,treeId:null,tab:'production',collectionId:null});
});

test('BOM 使用产品路由并隔离资料夹、搜索及排序参数', () => {
  const href = 'https://example.test/dev-management/versions/?materialFolder=7&materialSearch=a&materialSort=size-desc&x=1#record';
  const url = materialSelectionUrl(href, { source: 'archive', productId: 101, tab: 'bom', collectionId: 9 });
  assert.deepEqual(readMaterialSelection(url), {
    source: 'archive', productId: 101, treeId: null, tab: 'bom', collectionId: null,
  });
  for (const key of ['materialFolder', 'materialSearch', 'materialSort', 'materialCollection']) {
    assert.equal(url.searchParams.has(key), false);
  }
  assert.equal(url.searchParams.get('x'), '1');
  assert.equal(url.hash, '#record');
  url.searchParams.set('materialCollection', '9');
  assert.equal(readMaterialSelection(url).collectionId, null);
  assert.equal(readMaterialSelection(materialSelectionUrl(url, {
    source: 'archive', productId: 101, tab: 'production', collectionId: 9,
  })).collectionId, 9);
});


test('相同产品与资料夹编号不能跨资料区恢复目录',()=>{
  const state={folderId:5,search:'原理',sort:'size-desc'};
  const url=materialLocationUrl('https://example.test/dev-management/versions/','archive:101',state,7,'development');
  assert.deepEqual(readMaterialLocation(url,'archive:101',7,'development'),state);
  assert.deepEqual(readMaterialLocation(url,'archive:101',7,'production'),{folderId:null,search:'',sort:'name-asc'});
});
