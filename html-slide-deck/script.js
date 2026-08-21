const slides = [...document.querySelectorAll('.slide')];
const counter = document.querySelector('#counter');
let current = Math.max(0, Math.min(slides.length - 1, Number(location.hash.slice(1) || 1) - 1));

function scaleDeck() {
  const scale = Math.min(innerWidth / 1536, innerHeight / 864);
  document.querySelector('.deck').style.transform = `translate(-50%, -50%) scale(${scale})`;
}

function show(index) {
  current = (index + slides.length) % slides.length;
  slides.forEach((slide, i) => slide.classList.toggle('active', i === current));
  counter.textContent = `${current + 1} / ${slides.length}`;
  history.replaceState(null, '', `#${current + 1}`);
}

document.querySelector('#prev').addEventListener('click', () => show(current - 1));
document.querySelector('#next').addEventListener('click', () => show(current + 1));
addEventListener('keydown', (event) => {
  if (['ArrowRight', 'PageDown', ' '].includes(event.key)) show(current + 1);
  if (['ArrowLeft', 'PageUp'].includes(event.key)) show(current - 1);
  if (event.key === 'Home') show(0);
  if (event.key === 'End') show(slides.length - 1);
});
addEventListener('resize', scaleDeck);
if (window.lucide) window.lucide.createIcons();
scaleDeck();
show(current);
