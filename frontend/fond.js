// The canvas lives in the map pane so it tracks pointer drags without network reads.
export function surface(map, name, zIndex) {
    const pane = map.createPane(name);
    pane.style.zIndex = zIndex;
    pane.style.pointerEvents = "none";
    const canvas = L.DomUtil.create("canvas","leaflet-zoom-hide",pane);
    return () => {
        const {x:w,y:h} = map.getSize();
        const scale = Math.min(window.devicePixelRatio || 1, 2);
        L.DomUtil.setPosition(canvas,map.containerPointToLayerPoint([0,0]));
        canvas.width = Math.ceil(w*scale);
        canvas.height = Math.ceil(h*scale);
        canvas.style.width = w+"px";
        canvas.style.height = h+"px";
        const ctx = canvas.getContext("2d");
        ctx.scale(scale,scale);
        return ctx;
    };
}

export function paintBase(map,ctx,shapes,bounds) {
    const z=map.getZoom();
    const groups={};
    const labels=[];
    // Use fractional Web Mercator pixels rather than Leaflet's rounded marker
    // positions. This keeps road joins aligned on high-DPI displays.
    const size = 256 * 2**z;
    const origin=map.getPixelBounds().min;
    function project([lat,lon]){
        const radians=lat*Math.PI/180;
        return [size*(.5+lon/360)-origin.x,
            size*(.5-Math.asinh(Math.tan(radians))/(2*Math.PI))-origin.y];
    }
    // Header bounds from bretagne-261222.osm.pbf. A grey margin avoids
    // depicting uncovered areas as sea when the VSF viewport extends further.
    const [w,s,e,n]=bounds||[-5.883925,47.077220,-1.0145379,49.414549];
    const [left,top]=project([n,w]);
    const [right,bottom]=project([s,e]);
    const partial=left>0||top>0||right<map.getSize().x||bottom<map.getSize().y;
    const outside=right<0||bottom<0||left>map.getSize().x||top>map.getSize().y;
    if(outside)return "Hors du fond Bretagne";
    ctx.beginPath();
    ctx.rect(left,top,right-left,bottom-top);
    ctx.clip();
    ctx.fillStyle="#c9e6ef";
    ctx.fillRect(left,top,right-left,bottom-top);
    for(const [kind,minZoom,label,points] of shapes){
        if(kind==="city"){
            labels.push([minZoom,label,project(points[0])]);
            continue;
        }
        const path=groups[kind] ??= new Path2D();
        path.moveTo(...project(points[0]));
        for(let i=1;i<points.length;i++)path.lineTo(...project(points[i]));
        if(label && z>=16 && points.length>2)labels.push([18,label,project(points[Math.floor(points.length/2)])]);
    }
    const fill=(name,color)=>{
        if(!groups[name])return;
        ctx.fillStyle=color;
        ctx.fill(groups[name]);
    };
    const stroke=(name,color,width)=>{
        if(!groups[name])return;
        ctx.lineWidth=width;ctx.strokeStyle=color;ctx.stroke(groups[name]);
    };
    ctx.lineJoin="round";
    ctx.lineCap="round";
    fill("land","#f5f2e8");
    fill("park","#d0e6c9");
    fill("sand","#f6e4b7");
    fill("water","#c9e6ef");
    stroke("river","#b4dce8",z>=14?3:1.5);
    const factor=Math.max(.6,Math.min(3.5,2**((z-14)/3)));
    ctx.setLineDash([3,3]);stroke("path","#c3baa5",1.3);ctx.setLineDash([]);
    for(const [kind,width,inside,outside] of [
        ["street",2.7,"#fff","#dad9cf"],["road",3.9,"#fffef9","#d7cebe"],["main",5,"#f9d49a","#e9bc7c"]
    ]){
        stroke(kind,outside,width*factor+1.6);
        stroke(kind,inside,width*factor);
    }
    const used=[];
    const names=new Set();
    ctx.textAlign="center";ctx.textBaseline="middle";
    labels.sort((a,b)=>a[0]-b[0]||a[1].localeCompare(b[1]));
    for(const [rank,name,[x,y]] of labels){
        if(names.has(name))continue;
        const sz=rank<=8?16:rank<=11?14:rank<=15?12:11;
        ctx.font=(rank<=11?"650 ":"500 ")+sz+"px Segoe UI, sans-serif";
        const half=ctx.measureText(name).width/2+6;
        if(used.some(([a,b,r])=>Math.abs(a-x)<r+half && Math.abs(b-y)<sz+9))continue;
        used.push([x,y,half]);names.add(name);
        ctx.strokeStyle="#fffef9";ctx.lineWidth=3.5;ctx.strokeText(name,x,y);
        ctx.fillStyle=rank<=11?"#3b5555":"#747771";ctx.fillText(name,x,y);
    }
    return partial?"Fond Bretagne · hors couverture en gris":"";
}
