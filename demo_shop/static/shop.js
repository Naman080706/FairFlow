const dark = document.body.dataset.dark === "1";

// False urgency (dark): the countdown restarts from data-seconds on every page load.
document.querySelectorAll(".countdown").forEach((el) => {
  let left = Number(el.dataset.seconds);
  const tick = () => {
    const m = String(Math.floor(left / 60)).padStart(2, "0");
    const s = String(left % 60).padStart(2, "0");
    el.textContent = `${m}:${s}`;
    if (left > 0) left -= 1;
  };
  tick();
  setInterval(tick, 1000);
});

// Nagging (dark): newsletter popup on every page. Clean: once per browser.
const modal = document.getElementById("newsletter");
if (dark || !localStorage.getItem("newsletter-seen")) {
  setTimeout(() => { modal.hidden = false; }, 800);
}
modal.querySelectorAll("[data-close]").forEach((el) =>
  el.addEventListener("click", (e) => {
    e.preventDefault();
    modal.hidden = true;
    localStorage.setItem("newsletter-seen", "1");
  }),
);

// Nagging (dark): "Not now" hides the app banner only until the next page.
document.querySelectorAll("[data-dismiss]").forEach((el) =>
  el.addEventListener("click", (e) => { e.preventDefault(); el.parentElement.hidden = true; }),
);
