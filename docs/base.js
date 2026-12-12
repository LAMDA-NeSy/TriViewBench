const repo='https://github.com/LAMDA-NeSy/TriViewBench', dataset=repo+'/tree/main/aitest/dataset/4level'
document.querySelector('header').innerHTML=`<nav><a class="brand" href="index.html"><img src="mark.svg" width="27" alt="">TriViewBench</a><div><a href="index.html">Overview</a><a href="leaderboard.html">Leaderboard</a><a href="docs.html">Docs</a><a href="${repo}">GitHub ↗</a></div></nav>`
for(const a of document.querySelectorAll('nav div a'))if(a.getAttribute('href')===(location.pathname.split('/').pop()||'index.html'))a.setAttribute('aria-current','page')
document.querySelector('footer').innerHTML=`<span>TriViewBench · Nanjing University</span><span><a href="mailto:chenyy@lamda.nju.edu.cn">Yu-Yang Chen ↗</a> &nbsp; <a href="mailto:guolz@lamda.nju.edu.cn">Lan-Zhe Guo ↗</a></span>`
for(const a of document.querySelectorAll('[data-path]'))a.href=repo+a.dataset.path
for(const a of document.querySelectorAll('[data-dataset]'))a.href=dataset
for(const b of document.querySelectorAll('[data-copy]'))b.onclick=async()=>{try{await navigator.clipboard.writeText(b.parentNode.nextElementSibling.innerText);b.textContent='Copied'}catch{b.textContent='Select text below'}setTimeout(()=>b.textContent='Copy',2200)}
