import test from "node:test";
import assert from "node:assert/strict";
import {searches,clean,forSpot} from "../frontend/recherche-web.js";

test("aucun identifiant ni nom VSF transmis, requêtes mutualisées",()=>{
    const p={name:"Confidentiel Kamali",type:"Parking",slug:"paimpol",id:98463,kind:"spot"};
    const one=searches([p],"paimpol");
    assert.deepEqual(one,searches([p,p],"paimpol"));
    assert.deepEqual(searches([{...p,kind:"service"}],"paimpol"),[]);
    assert.deepEqual(searches([p],"lanloup"),[]);
    assert.doesNotMatch(JSON.stringify(one),/Kamali|98463/);
    assert.ok(one.some(x=>x.query==="Paimpol parking"));
});

test("domaine imposé, liens connus exclus et attribution au seul spot",()=>{
    const task={host:"plehedel.fr",slug:"plehedel",query:"parking"};
    const candidate={url:"https://plehedel.fr/parking-etang/",title:"Parking de l’étang"};
    const point={name:"Étang",kind:"spot",slug:"plehedel"};
    assert.ok(forSpot(point,clean(candidate,task,new Set())));
    assert.ok(!forSpot({...point,kind:"service"},candidate));
    assert.ok(!forSpot({...point,name:"Parking"},{...candidate,slug:"plehedel"}));
    assert.ok(!clean({...candidate,url:"https://plehedel.fr.example.org/"},task,new Set()));
    assert.ok(!clean(candidate,task,new Set(["plehedel.fr/parking-etang"])));
});

test("précision à partir des seuls titres publics",()=>{
    const p={name:"Adresse privée test",public_titles:["Aire de stationnement Pierre Loti"],type:"Parking CC",slug:"paimpol",kind:"spot"};
    assert.ok(searches([p],"paimpol").some(t=>t.query==="Paimpol pierre loti"));
    assert.doesNotMatch(JSON.stringify(searches([p],"paimpol")),/privée/i);
});
