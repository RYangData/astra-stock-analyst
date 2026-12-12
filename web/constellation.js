// Three.js sector constellation — stars clustered by sector, sized by composite,
// coloured by rating. Hover tooltip + click fly-to. Bloom for the glow.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';

export class Constellation {
  constructor(container, { onSelect } = {}) {
    this.container = container;
    this.onSelect = onSelect || (() => {});
    this.stars = [];
    this._init();
  }

  _init() {
    const w = window.innerWidth, h = window.innerHeight;
    this.scene = new THREE.Scene();
    this.scene.fog = new THREE.FogExp2(0x05070d, 0.012);

    this.camera = new THREE.PerspectiveCamera(58, w / h, 0.1, 2000);
    this.camera.position.set(0, 16, 96);

    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.renderer.setSize(w, h);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.container.appendChild(this.renderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.06;
    this.controls.enablePan = false;
    // Wheel-zoom OFF — it hijacked page scroll (the canvas is fixed full-screen).
    // The wheel now scrolls the page normally; drag still rotates the universe.
    this.controls.enableZoom = false;
    this.controls.minDistance = 18;
    this.controls.maxDistance = 220;
    this.controls.autoRotate = true;
    this.controls.autoRotateSpeed = 0.35;

    // Bloom
    this.composer = new EffectComposer(this.renderer);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.bloom = new UnrealBloomPass(new THREE.Vector2(w, h), 0.9, 0.5, 0.18);
    this.composer.addPass(this.bloom);

    // faint distant dust
    this._addDust();

    this.raycaster = new THREE.Raycaster();
    this.raycaster.params.Points = { threshold: 1.6 };
    this.mouse = new THREE.Vector2(-2, -2);

    window.addEventListener('resize', () => this._resize());
    this.renderer.domElement.addEventListener('pointermove', (e) => {
      this.mouse.x = (e.clientX / window.innerWidth) * 2 - 1;
      this.mouse.y = -(e.clientY / window.innerHeight) * 2 + 1;
      this._pointer = { x: e.clientX, y: e.clientY };
    });
    // Pointer leaving the canvas (or page scrolling it out of reach) must clear
    // the hover — otherwise a tooltip can linger over a star you can't see.
    const clearHover = () => {
      this.mouse.set(-2, -2);
      this._pointer = null;
      const tip = document.getElementById('startip');
      if (tip) tip.style.opacity = '0';
      document.body.style.cursor = '';
    };
    this.renderer.domElement.addEventListener('pointerleave', clearHover);
    window.addEventListener('scroll', clearHover, { passive: true });
    this.renderer.domElement.addEventListener('click', () => this._click());

    this._animate();
  }

  _addDust() {
    const n = 1400;
    const g = new THREE.BufferGeometry();
    const pos = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      const r = 280 + Math.random() * 600;
      const th = Math.random() * Math.PI * 2;
      const ph = Math.acos(2 * Math.random() - 1);
      pos[i*3] = r * Math.sin(ph) * Math.cos(th);
      pos[i*3+1] = r * Math.cos(ph);
      pos[i*3+2] = r * Math.sin(ph) * Math.sin(th);
    }
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    const m = new THREE.PointsMaterial({ color: 0x4a5570, size: 0.7, transparent: true, opacity: 0.5 });
    this.scene.add(new THREE.Points(g, m));
  }

  // Build the constellation from /api/universe data.
  build(data) {
    const sectors = data.sectors;
    const N = sectors.length;
    // Each sector gets a cluster centre on a tilted ring.
    this.clusterCentres = sectors.map((s, i) => {
      const ang = (i / N) * Math.PI * 2;
      const R = 52;
      return new THREE.Vector3(
        Math.cos(ang) * R,
        (Math.sin(i * 1.7) * 14),
        Math.sin(ang) * R
      );
    });

    const stars = data.stars;
    const n = stars.length;
    const positions = new Float32Array(n * 3);
    const colors = new Float32Array(n * 3);
    const sizes = new Float32Array(n);
    const col = new THREE.Color();

    stars.forEach((st, i) => {
      const c = this.clusterCentres[st.cluster] || new THREE.Vector3();
      // gaussian-ish scatter around the cluster centre
      const spread = 13;
      const p = new THREE.Vector3(
        c.x + (Math.random() - 0.5) * spread * 2,
        c.y + (Math.random() - 0.5) * spread,
        c.z + (Math.random() - 0.5) * spread * 2
      );
      positions[i*3] = p.x; positions[i*3+1] = p.y; positions[i*3+2] = p.z;
      // Unscored stars are dim cool-grey but still VISIBLE — so a tooltip always
      // points at something the eye can see (was near-black #3a4150 = invisible).
      col.set(st.score != null ? (st.color || '#8893a8') : '#7c89a3');
      colors[i*3] = col.r; colors[i*3+1] = col.g; colors[i*3+2] = col.b;
      // size by composite (scored bigger/brighter); unscored small but present
      sizes[i] = st.score != null ? 1.8 + (st.score / 100) * 4.0 : 1.6;
      st._pos = p;
    });
    this.stars = stars;

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geo.setAttribute('size', new THREE.BufferAttribute(sizes, 1));

    const mat = new THREE.ShaderMaterial({
      uniforms: { uTime: { value: 0 } },
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: `
        attribute float size; varying vec3 vColor; uniform float uTime;
        void main(){
          vColor = color;
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          float tw = 0.85 + 0.15 * sin(uTime * 2.0 + position.x * 0.5 + position.z);
          gl_PointSize = size * tw * (300.0 / -mv.z);
          gl_Position = projectionMatrix * mv;
        }`,
      fragmentShader: `
        varying vec3 vColor;
        void main(){
          vec2 uv = gl_PointCoord - 0.5;
          float d = length(uv);
          if (d > 0.5) discard;
          float a = smoothstep(0.5, 0.0, d);
          gl_FragColor = vec4(vColor, a);
        }`,
      vertexColors: true,
    });

    this.points = new THREE.Points(geo, mat);
    this.scene.add(this.points);
    this._sizes = sizes;
    this._baseSizes = sizes.slice();
  }

  _resize() {
    const w = window.innerWidth, h = window.innerHeight;
    this.camera.aspect = w / h; this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h); this.composer.setSize(w, h);
  }

  _hoverIndex() {
    if (!this.points) return -1;
    this.raycaster.setFromCamera(this.mouse, this.camera);
    const hits = this.raycaster.intersectObject(this.points);
    return hits.length ? hits[0].index : -1;
  }

  _click() {
    const i = this._hoverIndex();
    if (i < 0) return;
    const st = this.stars[i];
    this.flyTo(st._pos);
    this.onSelect(st);
  }

  // Recolour/resize a single star in place when its score updates (no rebuild).
  updateStar(ticker, score, rating) {
    if (!this.points) return;
    const i = this.stars.findIndex((s) => s.ticker === ticker.toUpperCase());
    if (i < 0) return;
    const recColor = { BUY: '#16f08a', HOLD: '#f5c451', SELL: '#ff5d6c' };
    const c = new THREE.Color(recColor[rating] || '#7c89a3');
    const colors = this.points.geometry.attributes.color;
    const sizes = this.points.geometry.attributes.size;
    colors.setXYZ(i, c.r, c.g, c.b);
    sizes.setX(i, score != null ? 1.8 + (score / 100) * 4.0 : 1.6);
    colors.needsUpdate = true; sizes.needsUpdate = true;
    this.stars[i].score = score; this.stars[i].rating = rating; this.stars[i].color = recColor[rating] || '#7c89a3';
  }

  flyTo(target) {
    if (!window.gsap) { this.controls.target.copy(target); return; }
    const cam = this.camera;
    const dest = target.clone().add(new THREE.Vector3(0, 6, 26));
    window.gsap.to(cam.position, { x: dest.x, y: dest.y, z: dest.z, duration: 1.6, ease: 'power3.inOut' });
    window.gsap.to(this.controls.target, { x: target.x, y: target.y, z: target.z, duration: 1.6, ease: 'power3.inOut' });
  }

  resetView() {
    if (!window.gsap) return;
    window.gsap.to(this.camera.position, { x: 0, y: 16, z: 96, duration: 1.8, ease: 'power3.inOut' });
    window.gsap.to(this.controls.target, { x: 0, y: 0, z: 0, duration: 1.8, ease: 'power3.inOut' });
  }

  _animate() {
    requestAnimationFrame(() => this._animate());
    const t = performance.now() * 0.001;
    if (this.points) this.points.material.uniforms.uTime.value = t;
    this.controls.update();

    // hover detection → tooltip + enlarge
    const tip = document.getElementById('startip');
    const i = this._hoverIndex();
    if (i >= 0 && this.stars[i]) {
      const st = this.stars[i];
      document.body.style.cursor = 'pointer';
      if (tip && this._pointer) {
        tip.style.left = this._pointer.x + 'px';
        tip.style.top = this._pointer.y + 'px';
        tip.style.opacity = '1';
        tip.querySelector('.t').textContent = st.ticker;
        tip.querySelector('.n').textContent = st.name || '';
        tip.querySelector('.r').textContent = st.rating
          ? `${st.rating} · ${st.score}/100` : 'not yet scored';
        tip.querySelector('.r').style.color = st.color;
      }
    } else {
      document.body.style.cursor = '';
      if (tip) tip.style.opacity = '0';
    }
    this.composer.render();
  }
}
