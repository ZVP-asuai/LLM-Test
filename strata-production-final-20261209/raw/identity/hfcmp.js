const https=require("https");
const want={"4448186216b3af4cc558bbce2c3213f01608f8f8b2e5267a9767971dd3ec8082":"shard1","6f3e21a5ae10c9124c2405061d89f90b575a0704b2927f059621b7936850b276":"shard2","bb24c1d9c42c129ad93d427d3be6ca9a8d5ca6bf07ca9a50ddca03328d08c702":"shard3","3d6a9aee4ade5740394da9bcb9fa22ea9343471f246af6914f8fcc8327ceab8e":"shard4","b1a82259702816a5330d7bd7607cd9676b11780e79ff7348c21103ff3ce49bd0":"mmproj"};
const sizes=new Set([10946624,49859583136,49376141504,12087983520,907543008]);
const repos=process.argv.slice(2);
function get(u){return new Promise((res,rej)=>{https.get(u,{headers:{"user-agent":"curl/8"}},r=>{let s="";r.on("data",d=>s+=d).on("end",()=>res({code:r.statusCode,body:s}))}).on("error",rej)})}
(async()=>{for(const r of repos){const u="https://huggingface.co/api/models/"+r+"/tree/main?recursive=true";
 try{const {code,body}=await get(u);let j;try{j=JSON.parse(body)}catch(e){console.log("=== "+r+" HTTP "+code+" raw "+body.slice(0,120));continue}
 if(!Array.isArray(j)){console.log("=== "+r+" HTTP "+code+" "+JSON.stringify(j).slice(0,200));continue}
 console.log("=== "+r+" entries="+j.length);
 for(const x of j){if(x.type!=="file")continue;const oid=x.lfs&&x.lfs.oid;const hit=oid&&want[oid]?" <<< MATCH "+want[oid]:(sizes.has(x.size)?" <<< SAME SIZE":"");
  if(hit||/Q4_K_XL|mmproj|mtp/i.test(x.path))console.log("  "+x.path+" size="+x.size+(oid?" sha256="+oid:"")+hit)}
 }catch(e){console.log("=== "+r+" ERR "+e.message)}}})();
