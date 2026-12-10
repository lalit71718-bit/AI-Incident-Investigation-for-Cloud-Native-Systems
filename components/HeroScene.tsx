"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";

const INK = 0x050505;
const ORCHID = 0xe048c4;
const ALABASTER = 0xf7f5ee;

// Light hero scene: cream-to-alabaster canvas (CSS), soft orchid horizon glow,
// an ink perspective floor grid, orchid diagonal beams and frosted wireframe polyhedra.
export function HeroScene({ className = "" }: { className?: string }) {
  const mountRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    } catch {
      return; // the CSS gradient behind stays as the fallback
    }
    const lowPower = (navigator.hardwareConcurrency ?? 8) <= 2;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, lowPower ? 1 : 1.75));
    renderer.setClearColor(0x000000, 0);
    mount.appendChild(renderer.domElement);
    renderer.domElement.style.cssText = "width:100%;height:100%;display:block";

    const scene = new THREE.Scene();
    scene.fog = new THREE.Fog(0xf3f0e6, 9, 30);
    const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 60);
    camera.position.set(0, 1.4, 11);
    camera.lookAt(0, -0.2, 0);

    scene.add(new THREE.AmbientLight(0xffffff, 1.15));
    const sun = new THREE.DirectionalLight(0xffffff, 1.4);
    sun.position.set(4, 8, 6);
    scene.add(sun);
    const pink = new THREE.PointLight(ORCHID, 30, 22);
    pink.position.set(-5, 1, 3);
    scene.add(pink);

    const disposables: { dispose: () => void }[] = [];
    const track = <T extends { dispose: () => void }>(o: T) => (disposables.push(o), o);

    // Perspective floor grid
    const floor = new THREE.Group();
    const gridPts: number[] = [];
    const size = 60;
    for (let i = -size; i <= size; i += 2) {
      gridPts.push(i, 0, -size, i, 0, size, -size, 0, i, size, 0, i);
    }
    const gridGeo = track(new THREE.BufferGeometry());
    gridGeo.setAttribute("position", new THREE.Float32BufferAttribute(gridPts, 3));
    const gridMat = track(new THREE.LineBasicMaterial({ color: INK, transparent: true, opacity: 0.12 }));
    floor.add(new THREE.LineSegments(gridGeo, gridMat));
    floor.position.y = -2.4;
    scene.add(floor);

    // Orchid diagonal axis beams
    const beams: THREE.Mesh[] = [];
    const beamGeo = track(new THREE.PlaneGeometry(40, 0.07));
    for (let i = 0; i < 3; i++) {
      const mat = track(new THREE.MeshBasicMaterial({ color: ORCHID, transparent: true, opacity: 0.5 - i * 0.12, side: THREE.DoubleSide }));
      const m = new THREE.Mesh(beamGeo, mat);
      m.rotation.z = (i % 2 === 0 ? 1 : -1) * (0.52 + i * 0.07);
      m.position.set(0, 0.8 - i * 0.6, -4 - i * 2);
      beams.push(m);
      scene.add(m);
    }

    // Frosted glass wireframe polyhedra
    const shapes: { mesh: THREE.Group; speed: THREE.Vector3; base: THREE.Vector3; amp: number }[] = [];
    const geos = [
      new THREE.IcosahedronGeometry(1.15, 0),
      new THREE.OctahedronGeometry(1.0, 0),
      new THREE.DodecahedronGeometry(0.9, 0),
      new THREE.TetrahedronGeometry(1.0, 0),
      new THREE.IcosahedronGeometry(0.7, 0),
      new THREE.OctahedronGeometry(0.6, 0),
    ].map((g) => track(g));
    const layout: [number, number, number, number][] = [
      [-5.6, 1.9, -1, 0],
      [5.8, 2.2, -2, 1],
      [-6.8, -0.9, 0, 2],
      [6.4, -0.6, 0, 3],
      [-3.2, 3.2, -4, 4],
      [3.6, 3.4, -3, 5],
    ];
    const glass = track(
      new THREE.MeshPhysicalMaterial({
        color: ALABASTER,
        transparent: true,
        opacity: 0.38,
        roughness: 0.08,
        metalness: 0,
        clearcoat: 1,
        clearcoatRoughness: 0.1,
        side: THREE.DoubleSide,
      }),
    );
    layout.forEach(([x, y, z, gi], i) => {
      const g = new THREE.Group();
      const geo = geos[gi];
      g.add(new THREE.Mesh(geo, glass));
      const edges = track(new THREE.EdgesGeometry(geo));
      const lineMat = track(new THREE.LineBasicMaterial({ color: i % 2 === 0 ? INK : ORCHID, transparent: true, opacity: i % 2 === 0 ? 0.85 : 1 }));
      g.add(new THREE.LineSegments(edges, lineMat));
      g.position.set(x, y, z);
      scene.add(g);
      shapes.push({
        mesh: g,
        speed: new THREE.Vector3(0.002 + i * 0.0004, 0.003 + i * 0.0003, 0.0015),
        base: new THREE.Vector3(x, y, z),
        amp: 0.12 + (i % 3) * 0.05,
      });
    });

    const resize = () => {
      const w = mount.clientWidth || 1;
      const h = mount.clientHeight || 1;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      // Narrow screens: pull the camera back so the shapes stay in frame.
      camera.position.z = w < 700 ? 15 : 11;
      camera.updateProjectionMatrix();
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(mount);

    const target = new THREE.Vector2(0, 0);
    const cur = new THREE.Vector2(0, 0);
    const onMove = (e: PointerEvent) => {
      const r = mount.getBoundingClientRect();
      target.set(((e.clientX - r.left) / r.width) * 2 - 1, -(((e.clientY - r.top) / r.height) * 2 - 1));
    };
    let scrollY = 0;
    const onScroll = () => (scrollY = Math.min(window.scrollY / Math.max(window.innerHeight, 1), 1.5));
    window.addEventListener("pointermove", onMove, { passive: true });
    window.addEventListener("scroll", onScroll, { passive: true });

    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let visible = true;
    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting));
    io.observe(mount);

    const clock = new THREE.Clock();
    let raf = 0;
    const frame = () => {
      raf = requestAnimationFrame(frame);
      if (!visible || document.hidden) return;
      const t = reduce ? 2 : clock.getElapsedTime();
      cur.lerp(target, 0.05);
      camera.position.x = cur.x * 0.9;
      camera.position.y = 1.4 + cur.y * 0.5 - scrollY * 0.6;
      camera.lookAt(0, -0.2 - scrollY * 0.3, 0);
      floor.position.z = reduce ? 0 : (t * 0.6) % 2;
      beams.forEach((b, i) => (b.position.x = Math.sin(t * 0.25 + i) * 1.2));
      shapes.forEach((s, i) => {
        s.mesh.rotation.x += reduce ? 0 : s.speed.x;
        s.mesh.rotation.y += reduce ? 0 : s.speed.y;
        s.mesh.rotation.z += reduce ? 0 : s.speed.z;
        s.mesh.position.y = s.base.y + Math.sin(t * 0.7 + i * 1.3) * s.amp - scrollY * (0.4 + (i % 3) * 0.2);
        s.mesh.position.x = s.base.x + cur.x * (0.3 + (i % 3) * 0.2);
      });
      renderer.render(scene, camera);
    };
    frame();

    return () => {
      cancelAnimationFrame(raf);
      io.disconnect();
      ro.disconnect();
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("scroll", onScroll);
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  return (
    <div className={`absolute inset-0 ${className}`} aria-hidden="true">
      {/* Cream to alabaster canvas with an orchid horizon glow; also the no-WebGL fallback */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(70% 38% at 50% 64%, rgba(224,72,196,0.14), transparent 70%), linear-gradient(180deg, #ece8dc 0%, #f1eee3 55%, #f7f5ee 100%)",
        }}
      />
      <div ref={mountRef} className="absolute inset-0" />
    </div>
  );
}
