// A deterministic stippled star chart that adapts to the available header space.
function drawOrbit() {
  const canvas = document.querySelector('canvas');
  if (!canvas) return;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = Math.min(3, window.devicePixelRatio || 1);
  canvas.width = w * ratio;
  canvas.height = h * ratio;
  const ctx = canvas.getContext('2d');
  const night = document.documentElement.dataset.theme === 'dark';
  const ink = night ? '#94b7ff' : '#2c5ed1';
  const paper = night ? '#202f4e' : '#e8effe';
  let seed = 34567;
  function rand() {
    seed = seed * 16807 % 2147483647;
    return seed / 2147483647;
  }
  const mobile = w < 600;
  const scale = mobile ? Math.min((w-205)/255, h/205) : Math.min(w/940, h/194);
  ctx.scale(ratio, ratio);
  ctx.translate(w - (mobile ? 81 : 258)*scale, h * (mobile ? .55 : .50));
  ctx.scale(scale, scale);
  ctx.fillStyle = ctx.strokeStyle = ink;
  function dot(x,y,r) {
    ctx.beginPath();
    ctx.arc(x,y,r,0,Math.PI*2);
    ctx.fill();
  }
  function star(x,y,r) {
    ctx.save();
    ctx.translate(x,y);
    ctx.beginPath();
    ctx.moveTo(0,-r);
    for(let i=0;i<4;i++) {
      ctx.quadraticCurveTo(0,0,r,0);
      ctx.rotate(Math.PI/2);
    }
    ctx.fill();
    ctx.restore();
  }
  function sphere(x,y,r,shade) {
    ctx.save();
    ctx.translate(x,y);
    ctx.fillStyle = paper;
    dot(0,0,r);
    ctx.lineWidth = .9;
    ctx.stroke();
    ctx.fillStyle = ink;
    ctx.clip();
    ctx.rotate(-.45);
    // Cylindrical bands and individual dots suggest a printed engraving.
    for(let i=0;i<r*r*4;i++) {
      const u = rand()*2-1, v = rand()*2-1;
      const z = Math.sqrt(1-u*u-v*v);
      if (!z) continue;
      const band = v + .24*z;
      const texture = Math.sin(44*band)+.55*Math.sin(93*band);
      const light = .82*v + .32*u - .58*z;
      if (rand() < shade + .55*light + .095*texture)
        dot(u*r,v*r,.19 + rand()*.52);
    }
    ctx.restore();
  }
  const edge = mobile ? -118 : -Math.min(630,(w-318)/scale - 258);
  for(let i=0;i<190;i++) {
    ctx.globalAlpha=.23+rand()*.62;
    dot(edge+rand()*(265-edge), rand()*206-103, .25+rand()*.78);
  }
  ctx.globalAlpha=1;
  const glints = [[-444,-31,7],[-325,64,5],[-218,-64,8],[-116,5,4],[-77,-68,4],
    [112,57,7],[159,-51,5],[220,20,4],[-385,18,3],[-190,36,3],[-56,78,5],[63,-78,4]];
  for(const [x,y,r] of glints) if(x>edge) star(x,y,r);
  function orbit(rx,ry,angle,dashed,front=false) {
    ctx.beginPath();
    ctx.lineWidth = dashed ? .85 : 1.1;
    ctx.setLineDash(dashed ? [3,4] : []);
    ctx.ellipse(0,0,rx,ry,angle,0,front ? Math.PI : Math.PI*2);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  ctx.save();
  ctx.beginPath();
  ctx.rect(edge,-200,1100,400);
  ctx.clip();
  ctx.globalAlpha=.6;
  orbit(435,89,-.19,true);
  orbit(314,65,-.24,false);
  orbit(219,57,-.26,true);
  ctx.restore();
  if(!mobile) {
    if (edge < -292) sphere(-292,45,15,.56);
    dot(-195,91,4);
    dot(-164,-17,4.5);
    sphere(190,-77,10,.4);
    dot(157,-7,3.5);
  }
  orbit(130,30,-.34,false);
  orbit(139,34,-.34,false);
  sphere(0,0,63,.56);
  orbit(130,30,-.34,false,true);
  orbit(139,34,-.34,false,true);
  sphere(96,2,6,.8);
  dot(-91,54,4);
  star(-88,-33,8);
}
