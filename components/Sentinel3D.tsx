"use client";

import { useEffect, useRef } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

// Metallic SRE "sentinel": a helmet-like core with a orchid visor that tracks the pointer.
export function Sentinel3D({ className = "" }: { className?: string }) {
  const mountRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
    } catch {
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    mount.appendChild(renderer.domElement);
    renderer.domElement.style.cssText = "width:100%;height:100%;display:block";

    const scene = new THREE.Scene();
    const pmrem = new THREE.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

    const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 50);
    camera.position.set(0, 0.3, 12.5);

    const metal = new THREE.MeshStandardMaterial({ color: 0xd9d6cc, metalness: 1, roughness: 0.22 });
    const dark = new THREE.MeshStandardMaterial({ color: 0x0a0a0c, metalness: 0.85, roughness: 0.3 });
    const glow = new THREE.MeshStandardMaterial({ color: 0xe048c4, emissive: 0xe048c4, emissiveIntensity: 1.8, roughness: 0.4 });

    const robot = new THREE.Group();
    scene.add(robot);

    const head = new THREE.Group();
    robot.add(head);
    const skull = new THREE.Mesh(new THREE.SphereGeometry(1.15, 48, 48), metal);
    skull.scale.set(1, 1.02, 1.05);
    head.add(skull);
    const visorShell = new THREE.Mesh(new THREE.SphereGeometry(1.0, 48, 32, 0, Math.PI * 2, 0.9, 0.95), dark);
    visorShell.rotation.x = -Math.PI / 2 + 0.05;
    visorShell.position.set(0, 0.05, 0.38);
    visorShell.scale.set(1.08, 0.9, 1.0);
    head.add(visorShell);
    const visor = new THREE.Mesh(new THREE.CapsuleGeometry(0.075, 0.9, 6, 16), glow);
    visor.rotation.z = Math.PI / 2;
    visor.position.set(0, 0.08, 1.15);
    head.add(visor);
    for (const side of [-1, 1]) {
      const ear = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 0.22, 32), dark);
      ear.rotation.z = Math.PI / 2;
      ear.position.set(side * 1.18, 0, 0);
      head.add(ear);
      const cap = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.17, 0.24, 24), glow);
      cap.rotation.z = Math.PI / 2;
      cap.position.set(side * 1.2, 0, 0);
      head.add(cap);
    }

    const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.34, 0.42, 0.5, 32), dark);
    neck.position.y = -1.3;
    robot.add(neck);
    const torso = new THREE.Mesh(new THREE.SphereGeometry(1.45, 48, 32, 0, Math.PI * 2, 0, Math.PI * 0.55), metal);
    torso.position.y = -3.05;
    torso.rotation.x = Math.PI;
    torso.scale.set(1.15, 1, 0.8);
    robot.add(torso);
    const emblem = new THREE.Mesh(new THREE.TorusGeometry(0.34, 0.07, 16, 48), glow);
    emblem.position.set(0, -2.35, 1.0);
    robot.add(emblem);
    const core = new THREE.Mesh(new THREE.SphereGeometry(0.12, 24, 24), glow);
    core.position.copy(emblem.position);
    robot.add(core);

    const ring = new THREE.Mesh(new THREE.TorusGeometry(2.1, 0.015, 8, 120), glow);
    ring.rotation.x = Math.PI / 2.4;
    ring.position.y = -0.2;
    robot.add(ring);

    const key = new THREE.DirectionalLight(0xffffff, 1.6);
    key.position.set(3, 4, 5);
    scene.add(key);
    const rim = new THREE.PointLight(0xe048c4, 18, 14);
    rim.position.set(-3.5, 1, 2.5);
    scene.add(rim);

    robot.position.y = 1.15;

    const resize = () => {
      const w = mount.clientWidth || 1;
      const h = mount.clientHeight || 1;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(mount);

    const target = { x: 0, y: 0 };
    const onMove = (e: PointerEvent) => {
      const r = mount.getBoundingClientRect();
      target.x = THREE.MathUtils.clamp(((e.clientX - r.left) / r.width - 0.5) * 2, -1.4, 1.4);
      target.y = THREE.MathUtils.clamp(((e.clientY - r.top) / r.height - 0.5) * 2, -1.4, 1.4);
    };
    window.addEventListener("pointermove", onMove, { passive: true });

    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let visible = true;
    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting));
    io.observe(mount);

    const clock = new THREE.Clock();
    let raf = 0;
    const frame = () => {
      raf = requestAnimationFrame(frame);
      if (!visible || document.hidden) return;
      const t = clock.getElapsedTime();
      head.rotation.y += (target.x * 0.6 - head.rotation.y) * 0.08;
      head.rotation.x += (target.y * 0.35 - head.rotation.x) * 0.08;
      robot.position.y = 1.15 + (reduce ? 0 : Math.sin(t * 1.2) * 0.07);
      ring.rotation.z = reduce ? 0 : t * 0.4;
      glow.emissiveIntensity = reduce ? 1.8 : 1.5 + Math.sin(t * 2.2) * 0.4;
      renderer.render(scene, camera);
    };
    frame();

    return () => {
      cancelAnimationFrame(raf);
      io.disconnect();
      ro.disconnect();
      window.removeEventListener("pointermove", onMove);
      scene.traverse((o) => {
        const m = o as THREE.Mesh;
        if (m.geometry) m.geometry.dispose();
      });
      [metal, dark, glow].forEach((m) => m.dispose());
      scene.environment?.dispose();
      pmrem.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  return <div ref={mountRef} className={className} role="img" aria-label="Interactive 3D sentinel robot" />;
}
