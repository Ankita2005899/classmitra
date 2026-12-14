(function(){
  const DAYS=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
  const SLOTS=[
    {time_slot:'07:00-09:00',display_time:'07:00 AM - 09:00 AM',slot_kind:'Practical',duration:'2 hr',title:'Practical (2 hr)',is_break:false},
    {time_slot:'09:00-10:00',display_time:'09:00 AM - 10:00 AM',slot_kind:'Lecture',duration:'1 hr',title:'Lecture 1 (1 hr)',is_break:false},
    {time_slot:'10:00-11:00',display_time:'10:00 AM - 11:00 AM',slot_kind:'Lecture',duration:'1 hr',title:'Lecture 2 (1 hr)',is_break:false},
    {time_slot:'11:00-11:30',display_time:'11:00 AM - 11:30 AM',slot_kind:'Break',duration:'30 min',title:'Break (30 min)',is_break:true},
    {time_slot:'11:30-12:30',display_time:'11:30 AM - 12:30 PM',slot_kind:'Lecture',duration:'1 hr',title:'Lecture 3 (1 hr)',is_break:false},
    {time_slot:'12:30-13:30',display_time:'12:30 PM - 01:30 PM',slot_kind:'Lecture',duration:'1 hr',title:'Lecture 4 (1 hr)',is_break:false},
  ];
  const PALETTES={
    'teal-morning':{bg:'#eef4f3',hdr:'#1f4d4a',htxt:'#ffffff',sub:'#cfe3df',acc:'#e8a317',card:'#ffffff',line:'#b9cdc9',brk:'#fff3d6',brkTxt:'#7a5200',ink:'#14212b',pracBg:'#edf4ff'},
    'amber-morning':{bg:'#fcf8ef',hdr:'#2b2118',htxt:'#ffffff',sub:'#f5d896',acc:'#e8a317',card:'#ffffff',line:'#dfd1b4',brk:'#fde8e4',brkTxt:'#9a2d1b',ink:'#2b2118',pracBg:'#fff8e6'},
    'classic-white':{bg:'#f4f6f9',hdr:'#1e3a5f',htxt:'#ffffff',sub:'#cfe0f5',acc:'#2f7d4f',card:'#ffffff',line:'#cbd5e1',brk:'#eefaf3',brkTxt:'#1f613b',ink:'#0f172a',pracBg:'#eff6ff'},
  };

  function wrapLines(ctx,text,maxW,maxLines){
    const words=String(text||'').trim().split(/\s+/).filter(Boolean);
    if(!words.length)return [];
    const lines=[];let cur='';
    for(const w of words){
      const test=cur?cur+' '+w:w;
      if(ctx.measureText(test).width<=maxW){cur=test}
      else{
        if(cur)lines.push(cur);
        cur=w;
        if(lines.length>=maxLines)break;
      }
    }
    if(cur&&lines.length<maxLines)lines.push(cur);
    return lines.slice(0,maxLines);
  }

  function renderCanvasPng(opts){
    const pal=PALETTES[opts.templateKey]||PALETTES['teal-morning'];
    const W=1400,H=640;
    const cv=document.createElement('canvas');
    cv.width=W;cv.height=H;
    const c=cv.getContext('2d');

    c.fillStyle=pal.bg;c.fillRect(0,0,W,H);

    c.fillStyle=pal.hdr;
    c.beginPath();c.roundRect(20,14,W-40,74,12);c.fill();
    c.fillStyle=pal.htxt;c.font='700 22px "Inter",system-ui,sans-serif';
    c.fillText(opts.title||'CLASSMITRA WEEKLY TIMETABLE (07:00 AM - 01:30 PM)',38,45);
    c.fillStyle=pal.sub;c.font='500 14px "Inter",system-ui,sans-serif';
    c.fillText(opts.subtitle||'2-Hr Practical (7-9 AM)  |  Two 1-Hr Lectures (9-11 AM)  |  30-Min Break (11-11:30 AM)  |  Two 1-Hr Lectures (11:30-1:30)',38,72);

    const x0=20,y0=100,timeW=232,dayW=Math.floor((W-40-timeW)/6),hdrH=42,rowH=80;
    c.lineWidth=1.5;c.strokeStyle=pal.line;
    c.fillStyle=pal.hdr;c.fillRect(x0,y0,timeW,hdrH);c.strokeRect(x0,y0,timeW,hdrH);
    c.fillStyle=pal.htxt;c.font='700 14px "Inter",system-ui,sans-serif';
    c.fillText('TIME SLOT',x0+16,y0+26);

    DAYS.forEach((d,ci)=>{
      const cx=x0+timeW+ci*dayW;
      c.fillStyle=pal.hdr;c.fillRect(cx,y0,dayW,hdrH);c.strokeRect(cx,y0,dayW,hdrH);
      c.fillStyle=pal.acc;c.font='700 14px "Inter",system-ui,sans-serif';
      c.fillText(d.toUpperCase(),cx+16,y0+26);
    });

    const slots=opts.slots||[];
    const mode=opts.cellMode||'student';
    SLOTS.forEach((sl,ri)=>{
      const ry=y0+hdrH+ri*rowH;
      const rBg=sl.is_break?pal.brk:(sl.slot_kind==='Practical'?pal.pracBg:pal.card);
      c.fillStyle=rBg;c.fillRect(x0,ry,timeW,rowH);c.strokeRect(x0,ry,timeW,rowH);
      c.fillStyle=sl.is_break?pal.brkTxt:pal.ink;
      c.font='700 13.5px "Inter",system-ui,sans-serif';
      c.fillText(sl.display_time,x0+12,ry+32);
      c.fillStyle=sl.is_break?pal.brkTxt:pal.hdr;
      c.font='600 12.5px "Inter",system-ui,sans-serif';
      c.fillText(sl.title,x0+12,ry+54);

      DAYS.forEach((day,ci)=>{
        const cx=x0+timeW+ci*dayW;
        c.fillStyle=rBg;c.fillRect(cx,ry,dayW,rowH);c.strokeRect(cx,ry,dayW,rowH);
        if(sl.is_break){
          c.fillStyle=pal.brkTxt;c.font='700 13px "Inter",system-ui,sans-serif';
          c.fillText('BREAK (30m)',cx+34,ry+45);
          return;
        }
        const hit=slots.find(x=>x.day_of_week===day&&x.time_slot===sl.time_slot);
        if(!hit){
          c.fillStyle='#94a3b8';c.font='500 12.5px "Inter",system-ui,sans-serif';
          c.fillText(mode==='staff'?'Free':'Open Slot',cx+16,ry+44);
          return;
        }
        c.fillStyle=pal.ink;c.font='700 13px "Inter",system-ui,sans-serif';
        const lines=wrapLines(c,hit.subject,dayW-18,2);
        lines.forEach((ln,li)=>c.fillText(ln,cx+10,ry+24+li*16));
        const subLine=mode==='staff'?`${hit.department||''} ${hit.year||''}-${hit.division||''}`:(hit.staff_name||'');
        c.fillStyle=pal.hdr;c.font='600 11.5px "Inter",system-ui,sans-serif';
        const subLines=wrapLines(c,subLine,dayW-18,1);
        if(subLines[0])c.fillText(subLines[0],cx+10,ry+66);
      });
    });

    return cv.toDataURL('image/png');
  }

  function renderHotspotsHtml(slots){
    const W=1400,H=640,x0=20,y0=100,timeW=232,dayW=Math.floor((W-40-timeW)/6),hdrH=42,rowH=80;
    const escAttr=v=>String(v||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const out=[];
    SLOTS.forEach((sl,ri)=>{
      if(sl.is_break)return;
      const top=((y0+hdrH+ri*rowH)/H*100).toFixed(3);
      const ht=(rowH/H*100).toFixed(3);
      DAYS.forEach((day,ci)=>{
        const left=((x0+timeW+ci*dayW)/W*100).toFixed(3);
        const wd=(dayW/W*100).toFixed(3);
        const hit=(slots||[]).find(x=>x.day_of_week===day&&x.time_slot===sl.time_slot);
        const subj=hit?hit.subject:'';
        const lbl=subj?`Open ${subj} (${day} ${sl.display_time})`:`${day} ${sl.display_time} — Open Slot`;
        out.push(`<button type="button" class="tt-hotspot ${subj?'filled':''}" style="left:${left}%;top:${top}%;width:${wd}%;height:${ht}%" data-opensubject="${escAttr(subj)}" data-openday="${escAttr(day)}" data-opentime="${escAttr(sl.display_time)}" data-openstaff="${escAttr(hit?hit.staff_name:'')}" title="${escAttr(lbl)}" aria-label="${esc(lbl)}"></button>`);
      });
    });
    return out.join('');
  }
  function esc(v){return String(v||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}

  window.ClassMitraTimetable={DAYS,SLOTS,PALETTES,renderCanvasPng,renderHotspotsHtml};
})();
