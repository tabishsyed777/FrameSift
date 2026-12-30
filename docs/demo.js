const tracks = [{
  "frames": 144,
  "segments": [
    {
      "start": 12,
      "end": 36,
      "label": "approach"
    },
    {
      "start": 43,
      "end": 78,
      "label": "lift"
    },
    {
      "start": 84,
      "end": 104,
      "label": "transfer"
    },
    {
      "start": 112,
      "end": 124,
      "label": "lower"
    }
  ],
  "offsets": [
    -8,
    -5,
    -2,
    0,
    2,
    5,
    8
  ],
  "rates_bp": [
    9000,
    9500,
    10000,
    10500,
    11000
  ]
}.segments,[
  {
    "start": 18,
    "end": 45,
    "label": "approach"
  },
  {
    "start": 52,
    "end": 91,
    "label": "lift"
  },
  {
    "start": 97,
    "end": 119,
    "label": "transfer"
  },
  {
    "start": 128,
    "end": 141,
    "label": "lower"
  }
]];

const video = document.querySelector('video');
const slider = document.querySelector('#frame');
const play = document.querySelector('#play');
function display(f) {
  slider.value = f;
  document.querySelector('#count').textContent = f;
  document.querySelector('#tracks').innerHTML = tracks.map((segments, i) => {
    const active = segments.find(s => f >= s.start && f < s.end);
    const bars = segments.map(s => '<i class="'+(active === s ? 'active':'')+'" style="left:'+s.start/1.44+'%;width:'+(s.end-s.start)/1.44+'%"></i>').join('');
    return (i ? 'Reference' : 'Original')+' · '+(active?.label || 'Idle')+'<div class="rail">'+bars+'<b style="left:'+f/1.44+'%"></b></div>';
  }).join('');
}
function seek(f) {
  video.pause();
  video.currentTime = (+f + .25) / 12;
  display(+f);
}
slider.oninput = () => seek(slider.value);
document.querySelectorAll('[data-frame]').forEach(b => b.onclick = () => seek(b.dataset.frame));
play.onclick = () => video.paused ? video.play() : video.pause();
video.onplay = () => {
  play.textContent = 'Pause';
  function tick() {
    if (!video.paused) {
      display(Math.min(143, Math.floor(video.currentTime * 12)));
      requestAnimationFrame(tick);
    }
  }
  tick();
};
video.onpause = () => play.textContent = 'Play clip';
video.onended = () => display(143);
// Buffer the short sample so scrubbing also works on servers without byte ranges.
display(52);
play.disabled = true;
video.onloadedmetadata = () => {
  seek(slider.value);
  play.disabled = false;
};
video.onerror = () => {
  play.disabled = true;
  play.textContent = 'Clip unavailable';
};
fetch('pick_place.mp4').then(response => {
  if (!response.ok) throw new Error('Clip unavailable');
  return response.blob();
}).then(blob => {
  video.src = URL.createObjectURL(blob);
}).catch(() => video.onerror());
