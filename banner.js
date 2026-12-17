/* PreventLoss.org: quiet OpsReveal promo for article sidebars.
   The popup and the mobile promo bar were removed on purpose: intrusive interstitials hurt reading and mobile search ranking. */
(function () {
  var side = document.querySelector('.sidebar');
  if (!side || side.querySelector('.tool-promo')) return;
  var card = document.createElement('aside');
  card.className = 'tool-promo';
  card.innerHTML = '<h2>Check your own numbers</h2><p>OpsReveal is our free audit tool. It looks at procurement costs and inventory risk in your browser, and nothing is uploaded.</p>' +
    '<a class="btn" href="https://opsreveal.preventloss.org/" target="_blank" rel="noopener">Open OpsReveal</a>';
  side.insertBefore(card, side.firstChild);
})();
