/* Investment Intelligence — global theme behaviour */
(function () {
  'use strict';

  document.addEventListener('click', function (event) {
    var toggle = event.target.closest('[data-nav-toggle]');
    if (toggle) {
      var nav = document.getElementById(toggle.getAttribute('aria-controls'));
      if (nav) {
        var open = nav.classList.toggle('is-open');
        toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      }
    }
  });

  /* Cart line item quantity changes submit the cart form. */
  document.addEventListener('change', function (event) {
    var input = event.target.closest('[data-cart-quantity]');
    if (input && input.form) input.form.requestSubmit ? input.form.requestSubmit() : input.form.submit();
  });
})();
