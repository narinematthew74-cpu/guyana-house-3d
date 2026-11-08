import type { Metadata } from "next";
import "leaflet/dist/leaflet.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "Guyana House 3D",
  description: "Turn floor plans into an interactive 3D home. Review AI detections, choose Guyanese materials, and plan your lot and yard.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
