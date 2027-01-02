// Makes the unchanged dashboard talk to Firebase instead of the Pi.
firebase.initializeApp(window.FIREBASE_CONFIG);
(() => {
  const auth = firebase.auth(), home = firebase.database().ref('home');
  const realFetch = window.fetch.bind(window), RealSocket = window.WebSocket;
  let latest = null, offset = 0, socket = null;
  let ready; const firstState = new Promise(r => ready = r);

  const age = () => latest ? (Date.now() + offset - latest.at) / 1000 : Infinity;
  const online = () => age() < 35;

  function snapshot() {               // advance the counters by the data's age
    const d = JSON.parse(latest.data), s = Math.max(0, Math.round(age()));
    d.sched.lsec = (d.sched.lsec + s) % 86400;
    d.sched.epoch += s;
    d.sched.timers.forEach(t => t.rem = Math.max(0, t.rem - s));
    if (d.sensor.valid) d.sensor.age_s += s;
    return d;
  }
  function push() {
    if (!socket || !latest) return;
    if (!online()) return socket.close();
    const d = snapshot(), emit = m => socket.onmessage && socket.onmessage({data: JSON.stringify(m)});
    socket.onopen && socket.onopen();
    emit({t: 'relays', relays: d.relays});
    emit({t: 'sensor', d: d.sensor});
    emit({t: 'sched', d: d.sched});
  }

  window.WebSocket = function (url, protocols) {
    if (!String(url).startsWith(`ws://${location.hostname}:`)) return new RealSocket(url, protocols);
    const fake = {readyState: 1, close() { this.readyState = 3; socket = null; this.onclose && this.onclose(); }};
    socket = fake;
    setTimeout(push);
    return fake;
  };
  Object.assign(window.WebSocket, {CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3});

  const reply = (body, status = 200) =>
    new Response(body, {status, headers: {'Content-Type': 'application/json'}});

  async function send(path, method, body) {
    if (!online()) return reply('{"ok":false,"error":"Home is offline"}', 503);
    const cmd = home.child('commands').push();
    const result = home.child('results').child(cmd.key);
    await cmd.set({path, method, form: JSON.stringify(Object.fromEntries(new URLSearchParams(body || ''))),
                   at: firebase.database.ServerValue.TIMESTAMP});
    return new Promise(done => {
      const finish = r => { clearTimeout(timer); result.off(); done(r); };
      const timer = setTimeout(() => { cmd.remove(); finish(reply('{"ok":false,"error":"Timed out"}', 504)); }, 10000);
      result.on('value', s => {
        const v = s.val();
        if (v) { finish(reply(v.body, v.status)); result.remove(); }
      });
    });
  }

  window.fetch = async (url, options = {}) => {
    if (typeof url !== 'string' || !url.startsWith('/api/')) return realFetch(url, options);
    await firstState;
    const method = (options.method || 'GET').toUpperCase();
    if (method !== 'GET') return send(url, method, options.body);
    if (!online()) throw new Error('Home is offline');
    const d = snapshot();
    if (url === '/api/relays') return reply(JSON.stringify({ok: true, relays: d.relays}));
    return reply(JSON.stringify(url === '/api/sensor' ? d.sensor : d.sched));
  };

  function signIn() {
    const b = document.createElement('button');
    b.textContent = 'Sign in with Google';
    b.style.cssText = 'position:fixed;inset:0;z-index:9999;width:100%;border:0;background:#150b08;color:#fff;font:18px sans-serif';
    b.onclick = () => auth.signInWithPopup(new firebase.auth.GoogleAuthProvider()).catch(e => alert(e.message));
    document.body.append(b);
    return b;
  }
  let overlay;
  auth.onAuthStateChanged(user => {
    if (!user) { overlay = overlay || signIn(); return; }
    overlay && overlay.remove();
    console.log('Your UID:', user.uid);
    firebase.database().ref('.info/serverTimeOffset').on('value', s => offset = s.val() || 0);
    home.child('state').on('value', s => { latest = s.val(); if (latest) { ready(); push(); } },
      e => alert(`Access denied. Add this UID to the database rules: ${user.uid}`));
  });
})();
