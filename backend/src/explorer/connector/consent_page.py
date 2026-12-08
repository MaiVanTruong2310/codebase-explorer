"""Khung HTML của trang đồng ý OAuth (và trang đăng nhập/lỗi đi kèm).

Nền là một quả cầu thuỷ tinh có sương bên trong, vẽ bằng một fragment shader WebGL thuần (không
thư viện). Màu và nhịp của sương cho biết trạng thái, chữ bên dưới nói trạng thái đó bằng lời:

- `ready` (xanh lam, sương gấp chậm): trang thông tin, đăng nhập, lỗi.
- `asking` (hổ phách, thở chậm): đang chờ người dùng đồng ý cấp quyền.
- `thinking` (tím, xoáy nhanh): đã bấm Đồng ý, đang chuyển về ứng dụng.
- `done` (xanh lục): giữ trong bảng màu để chuyển màu đi qua trạng thái trung gian.

Trang chạy dưới CSP chặt của `oauth_routes`: script chỉ được phép theo mã băm SHA-256 của đúng
đoạn `_SCRIPT` cố định bên dưới (`SCRIPT_SOURCE`), không có script nào khác. Dữ liệu động (trạng
thái) truyền qua thuộc tính `data-state`, không chèn vào script. Không ảnh, không font ngoài.

Không có WebGL thì hiện gradient tròn cùng màu ở chỗ quả cầu; không có JavaScript thì trang vẫn
dùng được (form là form HTML thường). Người dùng bật "giảm chuyển động" thì mỗi trạng thái chỉ
vẽ một khung hình tĩnh.
"""

from __future__ import annotations

import base64
import hashlib
import html
from typing import Literal

State = Literal["ready", "asking", "thinking", "done"]

_CSS = (
    "@property --tone{syntax:'<color>';inherits:true;initial-value:#8fb4ff}"
    ":root{color-scheme:dark;--tone:#8fb4ff;--fg:#f2f2f5;--fg2:rgba(242,242,245,.62);"
    "--orb-r:calc(min(150vw,100vh) / 4.7);transition:--tone .7s ease}"
    ":root[data-state=thinking]{--tone:#a78bff}:root[data-state=asking]{--tone:#ffb44d}"
    ":root[data-state=done]{--tone:#5df0a8}"
    "*{box-sizing:border-box}"
    "body{margin:0;min-height:100vh;background:#040406;color:var(--fg);"
    "font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;line-height:1.55}"
    ".orb,.grain{position:fixed;inset:0;width:100%;height:100%;pointer-events:none}"
    ".orb{z-index:0}.grain{z-index:3;opacity:.07}"
    # Quả cầu nằm ở 32% chiều cao màn hình đầu tiên và trôi theo trang khi cuộn (canvas cố
    # định nhưng script trừ scrollY khỏi tâm), để chữ không đè lên quả cầu.
    "body{position:relative}"
    ".orb-fallback{position:absolute;z-index:0;left:50%;top:32vh;width:calc(var(--orb-r) * 2);"
    "height:calc(var(--orb-r) * 2);transform:translate(-50%,-50%);border-radius:50%;"
    "pointer-events:none;background:radial-gradient(circle at 38% 32%,"
    "color-mix(in srgb,var(--tone) 35%,#fff) 0,var(--tone) 28%,"
    "color-mix(in srgb,var(--tone) 30%,#040406) 62%,#040406 100%);"
    "box-shadow:0 0 calc(var(--orb-r) * .6) color-mix(in srgb,var(--tone) 35%,transparent)}"
    ":root.gl .orb-fallback{display:none}"
    ".stage{position:relative;z-index:1;max-width:36rem;margin:0 auto;"
    "padding:calc(32vh + var(--orb-r) + 2.75rem) 1.25rem 3rem;text-align:center}"
    ".stage>*{animation:rise .7s cubic-bezier(.2,.7,.2,1) both;"
    "animation-delay:calc(450ms + var(--i,0) * 70ms)}"
    ".stage>:nth-child(2){--i:1}.stage>:nth-child(3){--i:2}.stage>:nth-child(4){--i:3}"
    "@keyframes rise{from{opacity:0;transform:translateY(16px)}}"
    ".brand{font-size:.72rem;font-weight:600;letter-spacing:.16em;text-transform:uppercase;"
    "color:var(--fg2);margin:0 0 .9rem}"
    "h1{font-size:clamp(26px,3.4vw,50px);font-weight:650;letter-spacing:-.035em;"
    "line-height:1.1;margin:0 0 .8rem}"
    ".sub{margin:0 auto;max-width:30rem;color:var(--fg2);font-size:1.02rem}"
    ".sub strong{color:var(--fg);font-weight:600}.sub a{color:var(--tone)}"
    # Dải sáng chạy qua dòng phụ khi đang xử lý.
    ":root[data-state=thinking] .sub{background:linear-gradient(100deg,var(--fg2) 40%,"
    "var(--fg) 50%,var(--fg2) 60%) 0 0/250% 100%;-webkit-background-clip:text;"
    "background-clip:text;color:transparent;animation:band 2.2s linear infinite}"
    "@keyframes band{from{background-position:100% 0}to{background-position:-150% 0}}"
    ".panel{margin:2rem auto 0;text-align:left;padding:1.4rem 1.4rem 1.3rem;"
    "border-radius:1.1rem;background:rgba(14,14,20,.62);border:1px solid rgba(242,242,245,.09);"
    "-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px)}"
    ".points{list-style:none;margin:0 0 1.1rem;padding:0;display:grid;gap:.4rem}"
    ".points li{position:relative;padding-left:1.6rem;font-size:.94rem;color:var(--fg2)}"
    ".points li::before{position:absolute;left:0;top:0;font-weight:700}"
    ".points .yes::before{content:'✓';color:var(--tone)}"
    ".points .no::before{content:'✕';color:var(--fg2)}"
    "code{font-family:ui-monospace,'Cascadia Code',Consolas,monospace;font-size:.82em;"
    "background:rgba(242,242,245,.08);color:var(--fg);padding:.1rem .42rem;border-radius:.38rem}"
    ".meta{display:grid;grid-template-columns:auto 1fr;gap:.4rem 1rem;margin:0 0 1.2rem;"
    "padding:.9rem 1rem;border-radius:.8rem;background:rgba(242,242,245,.035);font-size:.9rem}"
    ".meta dt{color:var(--fg2)}.meta dd{margin:0;overflow-wrap:anywhere}"
    "label{display:block;font-size:.85rem;color:var(--fg2);margin:0 0 .4rem}"
    "select{width:100%;font:inherit;color:var(--fg);padding:.68rem .85rem;border-radius:.7rem;"
    "border:1px solid rgba(242,242,245,.14);background:#0b0b12;cursor:pointer}"
    # Nút Đồng ý đứng trước trong DOM (nút mặc định khi nhấn Enter) nhưng hiển thị bên phải.
    ".actions{display:flex;flex-direction:row-reverse;gap:.7rem;margin-top:1.3rem}"
    "button{flex:1;font:inherit;font-weight:600;padding:.78rem 1.2rem;border-radius:999px;"
    "cursor:pointer;transition:transform .15s,box-shadow .2s,background .2s}"
    ".primary{background:var(--tone);color:#040406;border:1px solid var(--tone)}"
    ".primary:hover{transform:translateY(-1px);"
    "box-shadow:0 8px 30px color-mix(in srgb,var(--tone) 45%,transparent)}"
    ".secondary{background:rgba(242,242,245,.05);color:var(--fg);"
    "border:1px solid rgba(242,242,245,.16)}.secondary:hover{background:rgba(242,242,245,.1)}"
    "button:focus-visible,select:focus-visible,a:focus-visible{outline:2px solid var(--tone);"
    "outline-offset:3px}"
    "@media (max-width:480px){.panel{padding:1.15rem}.actions{flex-direction:column}}"
    "@media (prefers-reduced-motion:reduce){.stage>*,:root[data-state=thinking] .sub"
    "{animation:none}:root[data-state=thinking] .sub{color:var(--fg2);background:none}}"
)

# Fragment shader: một tam giác phủ màn hình, mọi thứ tính theo từng pixel (GLSL ES 1.0).
_FRAGMENT = r"""
precision highp float;
uniform vec2 uRes;uniform vec2 uCenter;uniform float uRadius;uniform float uPhase;
uniform float uEnergy;uniform float uBright;uniform float uSeed;uniform vec2 uPtr;
uniform vec3 uDeep;uniform vec3 uLight;uniform vec3 uRim;
float hash(vec3 p){p=fract(p*.3183099+.1);p*=17.;return fract(p.x*p.y*p.z*(p.x+p.y+p.z));}
float noise(vec3 x){vec3 i=floor(x);vec3 f=fract(x);f=f*f*(3.-2.*f);
 return mix(mix(mix(hash(i),hash(i+vec3(1,0,0)),f.x),mix(hash(i+vec3(0,1,0)),
 hash(i+vec3(1,1,0)),f.x),f.y),mix(mix(hash(i+vec3(0,0,1)),hash(i+vec3(1,0,1)),f.x),
 mix(hash(i+vec3(0,1,1)),hash(i+vec3(1,1,1)),f.x),f.y),f.z);}
float fbm(vec3 p){return .55*noise(p)+.3*noise(p*2.1)+.15*noise(p*4.3);}
void main(){
 vec2 frag=gl_FragCoord.xy;vec2 uv=(frag-uCenter)/uRadius;float r=length(uv);
 float px=1./uRadius;
 vec3 bg=vec3(.0012,.0012,.0018);
 bg+=uRim*exp(-max(r-1.,0.)*4.4)*.32*step(1.,r+px*2.);
 vec2 t=(uv-vec2(0.,-1.26))*vec2(1./1.15,1./.13);
 bg+=uDeep*exp(-dot(t,t)*1.4)*.3;
 vec3 ball=vec3(0.);
 if(r<1.+2.*px){
  vec2 xy=r>.999?uv/r*.999:uv;
  vec3 n=vec3(xy,sqrt(1.-dot(xy,xy)));
  vec3 ray=refract(vec3(0.,0.,-1.),n,1./1.4);
  float len=2.*dot(-ray,n);
  vec3 acc=vec3(0.);
  for(int i=0;i<10;i++){
   vec3 p=n+ray*len*((float(i)+.5)/10.);
   float fade=smoothstep(1.02,.35,length(p));
   vec3 s=p+vec3(uPtr*.15,0.);
   float a=uPhase*.7+s.y*(.6+uEnergy);float c=cos(a);float sn=sin(a);
   vec3 q=vec3(c*s.x+sn*s.z,s.y,-sn*s.x+c*s.z)*2.1;
   float w=fbm(q+vec3(3.1,7.4,1.7+uPhase*.25));
   float d=fbm(q+w*1.6);
   d=smoothstep(.4,.78,d)*fade;
   vec3 fc=mix(uDeep,uLight,smoothstep(.45,.9,d));
   float m=noise(q*1.6+w);
   float th=pow(1.-abs(2.*m-1.),10.)*(.5+uEnergy*2.2)*fade;
   acc+=fc*d*.3+uLight*th*.14;
  }
  ball=1.-exp(-acc*1.3);
  float e=1.-n.z;
  ball+=uRim*vec3(pow(e,2.1),pow(e,2.6),pow(e,3.3))*.85;
  vec2 h=xy-vec2(-.4,.47)-uPtr*.06;
  vec2 hr=vec2(.9397*h.x+.342*h.y,-.342*h.x+.9397*h.y)/vec2(.16,.09);
  ball+=vec3(exp(-pow(abs(hr.x),4.)-pow(abs(hr.y),4.)))*.8;
  vec2 g=xy-vec2(.44,-.5)+uPtr*.04;
  ball+=vec3(exp(-dot(g,g)/.01))*.1;
 }
 vec3 col=mix(bg,ball,smoothstep(1.+px,1.-px,r))*uBright;
 col+=(hash(vec3(frag,uSeed))-.5)*.018;
 gl_FragColor=vec4(pow(max(col,0.),vec3(1./2.2)),1.);
}
"""

_SCRIPT = r"""(function(){"use strict";
var doc=document.documentElement,NAMES=["ready","thinking","asking","done"];
var PAL=[[[.16,.3,.95],[.8,.9,1],[.5,.7,1]],[[.5,.18,1],[.35,.85,1],[.62,.5,1]],
[[1,.4,.06],[1,.88,.45],[1,.7,.3]],[[.05,.75,.45],[.8,1,.82],[.4,1,.7]]];
var SPEED=[.1,.75,.22,.08];
function energyOf(i,t){if(i===1)return .62+.16*Math.sin(3.1*t);
if(i===2){var s=Math.sin(2.4*t);return .5+.5*s*s;}return i===3?.26:.14;}
var target=Math.max(0,NAMES.indexOf(doc.getAttribute("data-state")||"ready"));
var blend=target,reduce=window.matchMedia("(prefers-reduced-motion: reduce)");
var head=document.querySelector("h1"),sub=document.querySelector(".sub");
var redraw=function(){};
function setState(name,h,s){target=NAMES.indexOf(name);doc.setAttribute("data-state",name);
if(head&&h)head.textContent=h;if(sub&&s)sub.textContent=s;redraw();}
var form=document.querySelector("form"),sent=false;
if(form)form.addEventListener("submit",function(e){
if(sent){e.preventDefault();return;}sent=true;
if(e.submitter&&e.submitter.value==="approve")setState("thinking",
"Đang cấp quyền cho Claude…","Trình duyệt sẽ chuyển về ứng dụng ngay sau đây.");
else setState("ready","Đang huỷ kết nối…","Claude sẽ không nhận được quyền nào.");});
var grain=document.querySelector(".grain");
function paintGrain(){if(!grain)return;var w=innerWidth,h=innerHeight,c=grain.getContext("2d");
if(!c)return;grain.width=w;grain.height=h;var img=c.createImageData(w,h);
var px=new Uint32Array(img.data.buffer);for(var i=0;i<px.length;i++){
var v=(Math.random()*255)|0;px[i]=0xff000000|(v<<16)|(v<<8)|v;}c.putImageData(img,0,0);}
paintGrain();
var canvas=document.querySelector(".orb");
var gl=canvas&&canvas.getContext("webgl",{antialias:false,alpha:false,depth:false,
stencil:false,powerPreference:"low-power"});
var VS="attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}";
var FS=document.getElementById("orb-fs");
function compile(type,src){var s=gl.createShader(type);gl.shaderSource(s,src);
gl.compileShader(s);return gl.getShaderParameter(s,gl.COMPILE_STATUS)?s:null;}
var prog=null;
if(gl&&FS){var v=compile(gl.VERTEX_SHADER,VS),f=compile(gl.FRAGMENT_SHADER,FS.textContent);
if(v&&f){prog=gl.createProgram();gl.attachShader(prog,v);gl.attachShader(prog,f);
gl.linkProgram(prog);if(!gl.getProgramParameter(prog,gl.LINK_STATUS))prog=null;}}
var resizeTimer=0;
window.addEventListener("resize",function(){clearTimeout(resizeTimer);
resizeTimer=setTimeout(function(){paintGrain();if(prog){resize();redraw();}},120);});
if(!prog)return;
doc.classList.add("gl");gl.useProgram(prog);
gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());
gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
var loc=gl.getAttribLocation(prog,"p");gl.enableVertexAttribArray(loc);
gl.vertexAttribPointer(loc,2,gl.FLOAT,false,0,0);
var U={};["uRes","uCenter","uRadius","uPhase","uEnergy","uBright","uSeed","uPtr","uDeep",
"uLight","uRim"].forEach(function(n){U[n]=gl.getUniformLocation(prog,n);});
var QUALITY=[1,.75,.55,.4],qi=0,W=1,H=1,dpr=1;
function resize(){dpr=Math.min(window.devicePixelRatio||1,2)*QUALITY[qi];
W=Math.max(1,Math.round(innerWidth*dpr));H=Math.max(1,Math.round(innerHeight*dpr));
canvas.width=W;canvas.height=H;gl.viewport(0,0,W,H);}
resize();
var S={time:0,phase:1.3,energy:energyOf(target,0),kick:0,intro:0,px:0,py:0,tx:0,ty:0};
function mixed(k){var i=Math.min(2,Math.floor(blend)),f=blend-i,a=PAL[i][k],b=PAL[i+1][k];
return [a[0]+(b[0]-a[0])*f,a[1]+(b[1]-a[1])*f,a[2]+(b[2]-a[2])*f];}
function lerpAt(fn){var i=Math.min(2,Math.floor(blend)),f=blend-i;
return fn(i)+(fn(i+1)-fn(i))*f;}
function step(dt){S.time+=dt;blend+=(target-blend)*(1-Math.exp(-3.2*dt));
S.kick*=Math.exp(-2.2*dt);
var e=lerpAt(function(i){return energyOf(i,S.time);})+S.kick*.7;
S.energy+=(e-S.energy)*(1-Math.exp(-5*dt));
S.phase+=dt*(lerpAt(function(i){return SPEED[i];})+S.kick*1.6);
S.intro=Math.min(1,S.intro+dt*1.7);var k=1-Math.exp(-4*dt);
S.px+=(S.tx-S.px)*k;S.py+=(S.ty-S.py)*k;}
function orbGeometry(){var e=1-Math.pow(1-S.intro,3);
return {e:e,r:Math.min(innerWidth*1.5,innerHeight)/4.7*(.8+.2*e),
x:innerWidth*(.5+S.px*.012),y:innerHeight*(.32+S.py*.012)-window.scrollY};}
function draw(){var o=orbGeometry();
gl.uniform2f(U.uRes,W,H);gl.uniform2f(U.uCenter,o.x*dpr,H-o.y*dpr);
gl.uniform1f(U.uRadius,o.r*dpr);gl.uniform1f(U.uPhase,S.phase);
gl.uniform1f(U.uEnergy,S.energy);gl.uniform1f(U.uBright,o.e);
gl.uniform1f(U.uSeed,(S.time*61.7)%97);gl.uniform2f(U.uPtr,S.px,-S.py);
gl.uniform3fv(U.uDeep,mixed(0));gl.uniform3fv(U.uLight,mixed(1));gl.uniform3fv(U.uRim,mixed(2));
gl.drawArrays(gl.TRIANGLES,0,3);}
var raf=0,last=0,frames=0,spent=0;
function frame(now){raf=0;var dt=last?Math.min(.1,(now-last)/1000):1/60;last=now;
step(dt);draw();frames++;spent+=dt;
if(frames>=45){if(spent/frames>.024&&qi<QUALITY.length-1){qi++;resize();}frames=0;spent=0;}
start();}
function start(){if(!raf&&!document.hidden&&!reduce.matches)raf=requestAnimationFrame(frame);}
function still(){blend=target;S.intro=1;S.kick=0;S.px=S.py=0;
S.energy=energyOf(target,0);draw();}
redraw=function(){if(reduce.matches)still();else start();};
document.addEventListener("visibilitychange",function(){
if(document.hidden){cancelAnimationFrame(raf);raf=0;}else{last=0;redraw();}});
if(reduce.addEventListener)reduce.addEventListener("change",function(){last=0;redraw();});
window.addEventListener("scroll",function(){if(reduce.matches)draw();},{passive:true});
window.addEventListener("pointermove",function(e){
S.tx=(e.clientX/innerWidth-.5)*2;S.ty=(e.clientY/innerHeight-.5)*2;});
window.addEventListener("pointerdown",function(e){if(reduce.matches)return;
if(e.target.closest&&e.target.closest("a,button,select,input,label,.panel"))return;
var o=orbGeometry(),dx=e.clientX-o.x,dy=e.clientY-o.y;
if(dx*dx+dy*dy<o.r*o.r)S.kick=1;});
redraw();})();"""

_SCRIPT_HASH = base64.b64encode(hashlib.sha256(_SCRIPT.encode()).digest()).decode()
SCRIPT_SOURCE = f"'sha256-{_SCRIPT_HASH}'"
"""Giá trị đưa vào `script-src` của CSP, khớp đúng đoạn script nội tuyến của trang."""


def render(title: str, lead: str, body: str = "", state: State = "ready") -> str:
    """Tài liệu HTML đầy đủ.

    `title` là văn bản thường (được escape ở đây). `lead` và `body` là HTML đã escape sẵn:
    `lead` là dòng phụ dưới tiêu đề, `body` (nếu có) nằm trong khung nội dung bên dưới.
    """
    safe_title = html.escape(title)
    panel = f"<section class='panel'>{body}</section>" if body else ""
    return ("<!doctype html>"
            f"<html lang='vi' data-state='{state}'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<meta name='color-scheme' content='dark'>"
            f"<title>{safe_title}</title><style>{_CSS}</style></head><body>"
            "<canvas class='orb' aria-hidden='true'></canvas>"
            "<div class='orb-fallback' aria-hidden='true'></div>"
            "<canvas class='grain' aria-hidden='true'></canvas>"
            "<main class='stage'><p class='brand'>Codebase Explorer</p>"
            f"<div class='status' aria-live='polite'><h1>{safe_title}</h1>"
            f"<p class='sub'>{lead}</p></div>{panel}</main>"
            f"<script type='x-shader/x-fragment' id='orb-fs'>{_FRAGMENT}</script>"
            f"<script>{_SCRIPT}</script></body></html>")
