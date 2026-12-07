// OPELSS front-end helpers
(function () {
  // ---- sidebar toggle (staff site, small screens)
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebarBackdrop");
  document.querySelectorAll("[data-toggle-sidebar]").forEach((btn) =>
    btn.addEventListener("click", () => {
      sidebar && sidebar.classList.toggle("active");
      backdrop && backdrop.classList.toggle("show");
    })
  );
  backdrop && backdrop.addEventListener("click", () => {
    sidebar.classList.remove("active");
    backdrop.classList.remove("show");
  });

  // ---- confirm before destructive actions: <form data-confirm="Are you sure?">
  document.querySelectorAll("form[data-confirm]").forEach((form) =>
    form.addEventListener("submit", (e) => {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    })
  );

  // ---- forms that need the device location: <form data-geo> with hidden inputs name=lat / name=lng
  // The form is only submitted after the browser returns a position (or refuses).
  document.querySelectorAll("form[data-geo]").forEach((form) => {
    const status = form.querySelector("[data-geo-status]");
    const setStatus = (html, cls) => {
      if (status) { status.innerHTML = html; status.className = "small mt-2 " + (cls || "text-muted"); }
    };
    form.addEventListener("submit", (e) => {
      if (form.dataset.geoDone === "1") return;
      e.preventDefault();
      const submit = form.querySelector("[type=submit]");
      if (!navigator.geolocation) {
        setStatus("This browser cannot share its location. Submitting without it.", "text-warning");
        form.dataset.geoDone = "1";
        form.requestSubmit ? form.requestSubmit(submit) : form.submit();
        return;
      }
      if (submit) submit.disabled = true;
      setStatus('<i class="fa-solid fa-location-crosshairs fa-beat"></i> Getting your location…');
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          form.querySelector("[name=lat]").value = pos.coords.latitude.toFixed(6);
          form.querySelector("[name=lng]").value = pos.coords.longitude.toFixed(6);
          setStatus('<i class="fa-solid fa-circle-check"></i> Location captured (±' + Math.round(pos.coords.accuracy) + " m)", "text-success");
          form.dataset.geoDone = "1";
          if (submit) submit.disabled = false;
          form.requestSubmit ? form.requestSubmit(submit) : form.submit();
        },
        (err) => {
          setStatus("Location unavailable (" + err.message + "). Submitting without it.", "text-warning");
          form.dataset.geoDone = "1";
          if (submit) submit.disabled = false;
          form.requestSubmit ? form.requestSubmit(submit) : form.submit();
        },
        { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 }
      );
    });
  });

  // ---- "use my current location" buttons that fill latitude / longitude inputs
  document.querySelectorAll("[data-fill-location]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const scope = btn.closest("form") || document;
      btn.disabled = true;
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          scope.querySelector("[name=latitude]").value = pos.coords.latitude.toFixed(6);
          scope.querySelector("[name=longitude]").value = pos.coords.longitude.toFixed(6);
          btn.disabled = false;
          btn.innerHTML = '<i class="fa-solid fa-check"></i> Filled (±' + Math.round(pos.coords.accuracy) + " m)";
        },
        (err) => { alert("Could not get location: " + err.message); btn.disabled = false; },
        { enableHighAccuracy: true, timeout: 15000 }
      );
    })
  );

  // ---- show / hide blocks from a select: <select data-reveal="other:#purposeDetail">
  document.querySelectorAll("select[data-reveal]").forEach((sel) => {
    const [value, target] = sel.dataset.reveal.split(":");
    const el = document.querySelector(target);
    const sync = () => el && el.classList.toggle("d-none", sel.value !== value);
    sel.addEventListener("change", sync);
    sync();
  });

  // ---- copy-to-clipboard buttons
  document.querySelectorAll("[data-copy]").forEach((btn) =>
    btn.addEventListener("click", () => {
      navigator.clipboard.writeText(btn.dataset.copy).then(() => {
        const old = btn.innerHTML;
        btn.innerHTML = '<i class="fa-solid fa-check"></i> Copied';
        setTimeout(() => (btn.innerHTML = old), 1500);
      });
    })
  );

  // ---- select-all checkbox helper: <input type=checkbox data-check-all=".perm-sales">
  document.querySelectorAll("[data-check-all]").forEach((box) =>
    box.addEventListener("change", () =>
      document.querySelectorAll(box.dataset.checkAll).forEach((c) => { if (!c.disabled) c.checked = box.checked; })
    )
  );
})();
