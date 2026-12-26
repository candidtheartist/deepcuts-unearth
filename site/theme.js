// Cover, light or dark for the site, and the matching app screenshots. The site opens in Cover (Cosmo's choice);
// the button goes Cover → light → dark → Cover, and a choice made there is kept. Cover is the app as it comes, with its pages
// in the colors of the song that's playing (the pink and green of Rejoicer's California Space Craft), light or dark as the
// device is set. The pages' img src already name the light shots, so the site opens in Cover without JavaScript too.
// To add a light-mode screenshot, put it in shots/light/ with the same name and list it here. A shot that isn't listed (the
// players, whose look follows the cover) shows its one file in every look.
(function(){
  var LIGHT=["resurface","unheard","shuffle","car","discover","foryou","labels","bestof-list","library","covers-row","covers-stack","friend","ipad","duo-resurface","duo-unheard","duo-shuffle","duo-discover","duo-library","duo-covers","duo-open-resurface","duo-open-unheard","duo-open-shuffle","duo-open-discover","duo-open-library","duo-open-covers","duo-up-resurface","duo-up-unheard","duo-up-shuffle","duo-up-discover","duo-up-library","duo-up-covers"];
  var NEXT={light:"dark",dark:"cover",cover:"light"};
  var LABEL={light:"Switch to dark mode",dark:"Switch to Cover colors",cover:"Switch to light mode"};
  var root=document.documentElement,btn=document.querySelector(".theme"),night=matchMedia("(prefers-color-scheme:dark)");
  function shade(t){return t==="cover"?(night.matches?"dark":"light"):t}
  // the file for screen n in shade s (light or dark)
  function file(n,s){
    return (s==="light"&&LIGHT.indexOf(n)>=0?"shots/light/":"shots/")+n+".jpg";
  }
  function path(n,t){return file(n,shade(t))}
  function current(){var t=root.dataset.theme;return t==="dark"||t==="light"?t:"cover"}
  window.dcShotPath=function(n){return path(n,current())};
  // A saved light or dark look: the pages name the Cover shots, so landing.css keeps each screenshot hidden until
  // it is marked data-on. The first pass marks the ones that already show the right file, and the rest once their
  // own file has loaded, so the Cover shots never show first. Later passes (the button, the device) mark at once.
  function shown(img){img.setAttribute("data-on","")}
  function apply(t,first){
    root.dataset.theme=t;
    document.querySelectorAll("img[data-shot]").forEach(function(img){
      var n=img.getAttribute("data-shot"),q=img.getAttribute("src").split("?")[1],v=q?"?"+q:"",moved=false;
      // The phones sit in a <picture> whose dark-device source the browser picks before this runs, so a first
      // visit on a dark device never shows the light shots. In Cover the picture keeps choosing by the device;
      // in light or dark both name the same file.
      var src=img.parentNode.tagName==="PICTURE"?img.parentNode.querySelector("source"):null;
      // moved: the file this device shows changes (a dark device shows the source's, a light one the img's)
      if(src){
        var d=file(n,t==="cover"?"dark":t)+v;
        if(src.getAttribute("srcset")!==d){src.setAttribute("srcset",d);if(night.matches)moved=true}
      }
      var p=(src?file(n,t==="cover"?"light":t):path(n,t))+v;
      if(img.getAttribute("src")!==p){img.setAttribute("src",p);if(!src||!night.matches)moved=true}
      if(img.hasAttribute("data-on"))return;
      if(!(first&&moved)){shown(img);return}
      // a Cover shot that finished just before this ran can still fire its load: wait for the file the shot names
      // now, this one or a newer one (the Duo tabs can move on before the first file has loaded)
      function done(e){
        var want=img.getAttribute("src").split("?")[0];
        if(e.type==="load"&&img.currentSrc.split("?")[0].slice(-want.length)!==want)return;
        img.removeEventListener("load",done);img.removeEventListener("error",done);shown(img);
      }
      img.addEventListener("load",done);img.addEventListener("error",done);
    });
    if(btn)btn.setAttribute("aria-label",LABEL[t]);
  }
  // If this runs so late that landing.css has already shown the shots (after 4 s), they stay showing and their own
  // files replace the Cover ones as they load, rather than going blank again
  var late=current()!=="cover"&&[].some.call(document.querySelectorAll("img[data-shot]"),function(i){return getComputedStyle(i).visibility==="visible"});
  root.setAttribute("data-js","");
  apply(current(),!late);
  if(btn)btn.addEventListener("click",function(){
    var t=NEXT[current()];
    try{localStorage.setItem("dc-theme",t)}catch(e){}
    apply(t);
  });
  // Cover follows the device between light and dark
  function follow(){if(current()==="cover")apply("cover")}
  if(night.addEventListener)night.addEventListener("change",follow);else if(night.addListener)night.addListener(follow);
})();

// Bands below the first screen rise into place as they come into view. Skipped with Reduce Motion, and on the
// sideways Features page, which has its own movement.
(function(){
  if(!window.IntersectionObserver||matchMedia("(prefers-reduced-motion:reduce)").matches)return;
  var wrap=document.querySelector(".wrap");
  if(document.body.classList.contains("features")&&wrap&&getComputedStyle(wrap).overflowX==="auto")return;
  var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add("in");io.unobserve(e.target)}})},{rootMargin:"0px 0px -6% 0px",threshold:.08});
  document.querySelectorAll(".wrap>section.band").forEach(function(el){if(el.getBoundingClientRect().top<innerHeight)return;el.classList.add("reveal");io.observe(el)});
})();
