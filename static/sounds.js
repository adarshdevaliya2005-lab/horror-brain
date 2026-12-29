// Every sound is made in code, so there are no audio files to load.
const Sound = (() => {
  let ctx, noise, on = true;
  try { on = localStorage.getItem("sound") !== "off"; } catch {}
  function ready() {
    if (!on) return false;
    ctx ??= new (window.AudioContext || window.webkitAudioContext)();
    if (ctx.state === "suspended") ctx.resume();
    if (!noise) {
      noise = ctx.createBuffer(1, ctx.sampleRate / 2, ctx.sampleRate);
      const d = noise.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    return true;
  }
  function envelope(node, at, volume, length) {
    const g = ctx.createGain();
    g.gain.setValueAtTime(.0001, at); g.gain.exponentialRampToValueAtTime(volume, at + .004); g.gain.exponentialRampToValueAtTime(.0001, at + length);
    node.connect(g).connect(ctx.destination);
  }
  function tone(from, to, length, volume, wait = 0, type = "sine") {
    const at = ctx.currentTime + wait, o = ctx.createOscillator(); o.type = type;
    o.frequency.setValueAtTime(from, at); o.frequency.exponentialRampToValueAtTime(to, at + length);
    envelope(o, at, volume, length); o.start(at); o.stop(at + length + .02);
  }
  function hiss(from, to, length, volume, wait = 0, q = 1) {
    const at = ctx.currentTime + wait, s = ctx.createBufferSource(), f = ctx.createBiquadFilter(); s.buffer = noise;
    f.type = "bandpass"; f.Q.value = q; f.frequency.setValueAtTime(from, at); f.frequency.exponentialRampToValueAtTime(to, at + length);
    s.connect(f); envelope(f, at, volume, length); s.start(at); s.stop(at + length + .02);
  }
  const click = (v = .25) => { hiss(3800, 1600, .022, v, 0, 2); tone(420, 160, .035, v * .7); };
  const sounds = {
    tap: () => click(),
    tick: () => { hiss(5200, 3000, .012, .16, 0, 3); tone(900, 500, .014, .05); },
    like: () => { click(.3); tone(95, 42, .16, .75, .02); tone(80, 38, .2, .6, .2); },      // a heartbeat
    skip: () => { click(.18); hiss(5200, 500, .2, .32, .01, .8); },                         // a blade through air
    saved: () => { hiss(900, 300, .26, .12, 0, 5); tone(130, 40, .26, .8, .34); hiss(500, 120, .1, .45, .34, .8); }, // lid closes
    watched: () => { click(.3); tone(330, 325, .28, .13, .03, "triangle"); tone(495, 490, .4, .13, .12, "triangle"); },
  };
  return {
    play(name) { try { if (ready()) sounds[name]?.(); } catch {} },
    get on() { return on; },
    toggle() { on = !on; try { localStorage.setItem("sound", on ? "on" : "off"); } catch {} return on; },
  };
})();
