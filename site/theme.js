// Light or dark for the site, and the matching app screenshots.
// To add a light-mode screenshot, put it in shots/light/ with the same name and list it here.
(function(){
  var LIGHT=["resurface","unheard","shuffle","discover","foryou","labels","library","player","bestof","bestof-list","car","duo-resurface","duo-unheard","duo-shuffle","duo-discover","duo-library","duo-open-resurface","duo-open-unheard","duo-open-shuffle","duo-open-discover","duo-open-library","duo-up-resurface","duo-up-unheard","duo-up-discover","duo-up-library"];
  var root=document.documentElement,btn=document.querySelector(".theme");
  function path(n,t){return (t==="light"&&LIGHT.indexOf(n)>=0?"shots/light/":"shots/")+n+".jpg"}
  window.dcShotPath=function(n){return path(n,root.dataset.theme==="dark"?"dark":"light")};
  function apply(t){
    root.dataset.theme=t;
    document.querySelectorAll("img[data-shot]").forEach(function(img){
      var n=img.getAttribute("data-shot"),v=(img.getAttribute("src").split("?")[1]||"");
      var p=path(n,t)+(v?"?"+v:"");
      if(img.getAttribute("src")!==p)img.setAttribute("src",p);
    });
    if(btn)btn.setAttribute("aria-label",t==="dark"?"Switch to light mode":"Switch to dark mode");
  }
  apply(root.dataset.theme==="dark"?"dark":"light");
  if(btn)btn.addEventListener("click",function(){
    var t=root.dataset.theme==="dark"?"light":"dark";
    try{localStorage.setItem("dc-theme",t)}catch(e){}
    apply(t);
  });
})();
