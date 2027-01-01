"use strict";
const $=id=>document.getElementById(id);
let lan=false, current, health, scenes, serial=0;
const titles=["全链路正常","域名解析失败","证书即将过期","首字节响应慢","ICMP 受阻 · HTTPS 正常","SSRF · 云元数据拦截","内网邻居表 · 掩码"];
const labels={dns:"域名解析",tcp:"连接建立",tls:"证书校验",http:"网页响应",icmp:"回显旁证",neighbors:"邻居表"};
const states={ok:"正常",warn:"注意",fail:"失败",skipped:"跳过",unknown:"未知",unavailable:"不可用"};
function node(tag,text,cls=""){
 const el=document.createElement(tag); el.textContent=text; el.className=cls; return el;
}
async function post(route,data){
 const headers={"Content-Type":"application/json"};
 if($("key").value)headers["X-API-Key"]=Array.from(new TextEncoder().encode($("key").value),x=>String.fromCharCode(x)).join("");
 const r=await fetch("/api/v1/"+route,{method:"POST",headers,body:JSON.stringify(data)});
 const body=await r.json(); if(!r.ok)throw Error(body.error.code); return body;
}
function reset(){
 serial++;current=null;$("chart").replaceChildren();$("details").replaceChildren();
 $("title").textContent="等待诊断";$("badge").textContent="尚未执行";
 $("target").disabled=!!$("scene").value;
 $("consent").hidden=!lan||!!$("scene").value;
 $("target").value=$("scene").value?(lan?"192.168.1.0/24":$("scene").value==="ssrf_blocked"?"云元数据拦截演示":"https://example.com"):"";
 $("target").placeholder=lan?"已授权私网 CIDR":"已授权站点 URL";
}
function mode(isLan){
 lan=isLan;$("a").className=lan?"":"active";$("b").className=lan?"active":"";
 $("scene").replaceChildren();$("agree").checked=false;
 scenes.forEach((v,i)=>{if((i===6)===lan)$("scene").add(new Option("离线演示 · "+titles[i],v))});
 $("scene").add(new Option("执行端实测","")); reset(); run();
}
function render(r){
 current=r;$("badge").textContent=r.data_source==="fixture"?"● 离线夹具演示":"● 执行端实测";
 const stages=r.stages,total=stages.reduce((t,s)=>t+s.duration_ms,0);
 $("title").textContent=(lan?"只读邻居表":"阶段耗时瀑布图")+"　/　"+Number(total.toFixed(2))+" ms";
 const head=node("div","","stage");
 for(const t of ["诊断阶段","状态","时间轴　 0 → "+total.toFixed(1)+" ms","耗时","原因码"])head.append(node("span",t));
 $("chart").replaceChildren(head);
 let start=0;
 for(const s of stages){
  const line=node("div","","stage"),ns="http://www.w3.org/2000/svg",svg=document.createElementNS(ns,"svg"),bar=document.createElementNS(ns,"rect");
  for(const [k,v] of Object.entries({x:start/(total||1)*100+"%",width:s.duration_ms?Math.max(.8,s.duration_ms/(total||1)*100)+"%":"0",height:12,y:3,rx:4,fill:"currentColor"}))bar.setAttribute(k,v);
  svg.append(bar);svg.setAttribute("class",s.status);start+=s.duration_ms;
  line.append(node("span",lan?"ARP 邻居表":s.name.toUpperCase()+"  "+labels[s.name]),node("span","● "+states[s.status],s.status),svg,node("span",s.duration_ms+" ms"),node("span",s.reason_code,s.status));$("chart").append(line);
 }
 const focus=stages.find(s=>["fail","warn","unknown","unavailable"].includes(s.status))||stages.find(s=>s.name==="http")||stages[0];
 const evidence=node("div","关键证据 · "+focus.name.toUpperCase(),"ok"),next=node("div","下一步排障","ok");
 const rows=focus.evidence.neighbors;
 if(rows){
  evidence.textContent="缓存条目 · "+rows.length+" 条";
  for(const row of rows){
   const line=node("div","","neighbor");
   const state={reachable:"可达",stale:"待确认",cached:"已缓存"}[row.state];
   line.append(node("span","#"+row.index+"　"+row.role),node("code",row.address),
               node("span",state,row.state==="stale"?"warn":"ok"),node("span","邻居表"));
   evidence.append(line);
  }
  if(!rows.length)evidence.append(node("p","授权范围内暂无记录"));
 }else evidence.append(node("p",Object.entries(focus.evidence).map(([k,v])=>k+" = "+v).join("　")||focus.reason_code));
 next.append(node("p",focus.next_step));$("details").replaceChildren(evidence,next);
}
async function run(){
 const id=++serial; const f=$("scene").value;
 try{
 const r=await post(lan&&!f?"lan-neighbors":"diagnose",f?{fixture:f}:lan?{cidr:$("target").value,authorized:$("agree").checked,mask_addresses:true}:{url:$("target").value});
 if(id===serial)render(r);
 }catch(e){if(id===serial){reset();$("title").textContent=e.message}}
}
async function preview(format){
 if(!current)return;
 try{
 const {text}=await post("report",{request_id:current.request_id,format});
 document.querySelector("pre").textContent=text;document.querySelector("dialog").showModal();
 $("save").onclick=()=>{const a=node("a","");a.download="pingserver."+format;a.href=URL.createObjectURL(new Blob([text]));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)};
 }catch(e){$("title").textContent=e.message}
}
$("theme").onclick=()=>document.body.classList.toggle("light");
$("json").onclick=()=>preview("json");$("md").onclick=()=>preview("md");
$("close").onclick=()=>document.querySelector("dialog").close();
$("scene").onchange=()=>{reset();if($("scene").value)run()};
$("a").onclick=()=>mode(false);$("b").onclick=()=>mode(true);$("run").onclick=run;
Promise.all(["/healthz","/api/v1/fixtures"].map(p=>fetch(p).then(r=>r.json()))).then(([h,f])=>{
 health=h;scenes=f;$("key").hidden=!h.keyed;
 $("guard").textContent="✓ 安全护栏　　域名白名单　 /　 全量 DNS 校验　 /　 IP 固定　 /　 LAN 默认关闭 · 只读邻居表 "+(h.lan?"已启用":"已关闭")+"　 /　 批量回显禁用　 /　 单站 ICMP "+(h.icmp?"已启用":"已关闭")+"　 /　 内网地址掩码";
 mode(false);
});