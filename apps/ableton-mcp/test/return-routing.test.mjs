import test from 'node:test';
import assert from 'node:assert/strict';
import {ToolService} from '../src/tool-service.mjs';
import {createRouter} from '../src/server.mjs';
import {toolContracts} from '../src/tool-contracts.mjs';
import { listedTools } from "./fixtures/list-tools.mjs";

test('Return routing is a read-only all-profile tool that forwards only the exact Return ID',async()=>{
 const calls=[],record={stateVersion:3,returnTrackId:'return-2',name:'C-Room',output:{supported:false,type:null,channel:null,availableTypes:[],availableChannels:[]}};
 const service=new ToolService({bridge:{request:async(method,args)=>{calls.push({method,args});return record;}}}),all=createRouter(service),core=createRouter(service,{toolProfile:'core'});
 const tool=(await listedTools(all)).find(t=>t.name==='get_return_routing');
 assert.equal(tool?.annotations.readOnlyHint,true);assert.equal(tool.annotations.destructiveHint,false);
 calls.length=0;
 const response=await all({id:2,method:'tools/call',params:{name:'get_return_routing',arguments:{returnTrackId:'return-2'}}});
 assert.deepEqual(response.result.structuredContent,record);assert.deepEqual(calls,[{method:'get_return_routing',args:{returnTrackId:'return-2'}}]);
 assert.equal((await core({id:3,method:'tools/call',params:{name:'get_return_routing',arguments:{returnTrackId:'return-2'}}})).error.code,-32601);
 const invalid=await all({id:4,method:'tools/call',params:{name:'get_return_routing',arguments:{returnTrackId:'return-2',dryRun:false}}});assert.equal(invalid.error,undefined);assert.equal(invalid.result.isError,true);assert.match(invalid.result.content[0].text,/invalid tool arguments/);assert.equal(calls.length,1);
});