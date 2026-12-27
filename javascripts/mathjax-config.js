// MathJax v3 配置：与 pymdownx.arithmatex 的 \( \) / \[ \] 定界符配合。
// 注意：本文件必须在 mathjax CDN 脚本之前加载（mkdocs.yml 中已保证顺序）。
window.MathJax = {
  tex: {
    inlineMath: [['\\(', '\\)']],
    displayMath: [['\\[', '\\]']],
    processEscapes: true,
    processEnvironments: true
  },
  options: {
    // 代码块/行内代码里的 \( \) 一律不当作公式
    skipHtmlTags: ['script', 'noscript', 'style', 'textarea', 'pre', 'code']
  }
};

// Material 的 navigation.instant 会以无刷新方式切换页面，MathJax 不会自动
// 对新注入的内容排版；监听 document$ 事件，在每次页面切换后补一次 typeset。
// document$ 由 Material 注入；若不存在（非 instant 场景）则退化为普通加载。
if (typeof document$ !== 'undefined') {
  document$.subscribe(function () {
    if (window.MathJax && MathJax.typesetPromise) {
      MathJax.typesetPromise().catch(function (err) {
        console.error('MathJax typeset failed:', err);
      });
    }
  });
}
