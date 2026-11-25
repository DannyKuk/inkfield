"use client";

import { Canvas } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";

// Test scene for #37: a ground plane and two boxes standing in for a wall and a piece of cover.
// Real map scenes (#80) replace the contents; the Canvas and controls stay.
export default function ThreeScene() {
  return (
    <Canvas camera={{ position: [8, 7, 10], fov: 45 }} shadows="percentage" frameloop="demand">
      <ambientLight intensity={0.6} />
      <directionalLight position={[5, 10, 5]} intensity={1.4} castShadow />

      <mesh rotation-x={-Math.PI / 2} receiveShadow>
        <planeGeometry args={[20, 20]} />
        <meshStandardMaterial color="#8a8f98" />
      </mesh>

      <mesh position={[-2, 1.5, 0]} castShadow receiveShadow>
        <boxGeometry args={[6, 3, 0.4]} />
        <meshStandardMaterial color="#c9ced6" />
      </mesh>
      <mesh position={[2.5, 0.6, 2.5]} castShadow receiveShadow>
        <boxGeometry args={[1.6, 1.2, 1.6]} />
        <meshStandardMaterial color="#d98e3f" />
      </mesh>

      <OrbitControls makeDefault target={[0, 0.5, 0]} maxPolarAngle={Math.PI / 2 - 0.05} />
    </Canvas>
  );
}
