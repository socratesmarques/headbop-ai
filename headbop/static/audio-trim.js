/* Metadata and listening stay local. FFmpeg validates/crops only the chosen window. */
window.HeadbopAudioTrim = class {
  constructor(changed) {
    this.changed=changed;this.loading=false;this.enabled=false;this.url=null;this.timer=null;this.version=0;
    this.$=id=>document.getElementById(id);this.i18n=window.headbopI18n;
    this.$('trim-range').addEventListener('input',()=>this.update(Number(this.$('trim-range').value),this.length));
    this.$('trim-start').addEventListener('change',()=>this.update(Number(this.$('trim-start').value),this.length));
    this.$('trim-duration').addEventListener('change',()=>this.update(this.start,Number(this.$('trim-duration').value)));
    this.$('trim-manual').addEventListener('click',()=>{this.enabled=true;this.total=86430;this.length=30;this.start=0;this.$('trim-controls').hidden=false;this.$('trim-manual').hidden=true;this.update(0,30);});
  }
  update(start,length) {
    const cap=Math.min(30,this.total);
    this.length=Math.max(.5,Math.min(cap,Number.isFinite(length)?length:30));
    this.start=Math.max(0,Math.min(86400,this.total-this.length,Number.isFinite(start)?start:0));
    this.$('trim-range').max=this.$('trim-start').max=Math.min(86400,this.total-this.length);
    this.$('trim-range').value=this.$('trim-start').value=String(Math.floor(this.start*10)/10);
    this.start=Number(this.$('trim-start').value);
    this.$('trim-duration').value=this.length;
    const format=value=>`${Math.floor(value/60)}:${(value%60).toFixed(1).padStart(4,'0')}`;
    this.i18n.bindText(this.$('trim-summary'),'trim.summary',{start:format(this.start),end:format(this.start+this.length),duration:this.length});
    this.player?.pause();
    if(this.player?.readyState>0) this.player.currentTime=this.start;
    this.changed();
  }
  load(file) {
    const version=++this.version;
    clearTimeout(this.timer);
    if(this.player){this.i18n.unbind(this.player);this.player.pause();this.player.removeAttribute('src');this.player.load();}
    if(this.url) URL.revokeObjectURL(this.url);
    this.enabled=false;this.loading=true;this.start=0;this.length=30;
    this.$('audio-trim').hidden=false;this.$('trim-controls').hidden=true;this.$('trim-manual').hidden=true;
    this.i18n.bindText(this.$('trim-status'),'trim.loading');
    const audio=document.createElement('audio');audio.id='trim-player';audio.controls=true;audio.preload='metadata';
    this.i18n.bindAttribute(audio,'aria-label','trim.listen');
    this.$('trim-player').replaceWith(audio);this.player=audio;
    const fallback=()=>{
      if(version!==this.version || !this.loading)return;
      clearTimeout(this.timer);this.loading=false;
      this.i18n.bindText(this.$('trim-status'),'trim.unavailable');this.$('trim-manual').hidden=false;this.changed();
    };
    audio.addEventListener('loadedmetadata',()=>{
      if(version!==this.version || !this.loading)return;
      if(!Number.isFinite(audio.duration)||audio.duration<.5){fallback();return;}
      clearTimeout(this.timer);this.total=audio.duration;this.loading=false;
      this.enabled=this.total>30.001;this.$('audio-trim').hidden=!this.enabled;this.$('trim-controls').hidden=!this.enabled;this.$('trim-manual').hidden=true;
      this.i18n.bindText(this.$('trim-status'),'trim.help');this.update(0,Math.min(30,this.total));
    });
    audio.addEventListener('error',fallback);
    audio.addEventListener('play',()=>{if(this.enabled&&(audio.currentTime<this.start||audio.currentTime>=this.start+this.length))audio.currentTime=this.start;});
    audio.addEventListener('seeking',()=>{if(this.enabled&&(audio.currentTime<this.start||audio.currentTime>this.start+this.length))audio.currentTime=this.start;});
    audio.addEventListener('timeupdate',()=>{if(this.enabled&&audio.currentTime>=this.start+this.length)audio.pause();});
    this.timer=setTimeout(fallback,8000);this.url=URL.createObjectURL(file);audio.src=this.url;audio.load();this.changed();
  }
  append(body) {
    if(this.loading) throw new Error('trim.loading');
    if(this.enabled){body.append('audio_start',String(this.start));body.append('audio_duration',String(this.length));}
    this.player?.pause();
  }
  setDisabled(busy){this.$('trim-controls').disabled=busy;this.$('trim-manual').disabled=busy;if(busy)this.player?.pause();}
};
