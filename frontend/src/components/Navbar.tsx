"use client";

import { Menu, X } from "lucide-react";
import Image from "next/image";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import SpecularButton from "@/components/SpecularButton";

const NAV_ITEMS = [
  { key: "home", label: "Home", href: "#top", sectionId: "home" },
  { key: "tracker", label: "Tracker", href: "/tracker", sectionId: "" },
  { key: "analytics", label: "Analytics", href: "/analytics", sectionId: "" },
  { key: "simulator", label: "Simulator", href: "/simulator", sectionId: "" },
  { key: "payloads", label: "Payloads", href: "/payloads", sectionId: "" },
  { key: "products", label: "Products", href: "/products", sectionId: "" },
  { key: "plan", label: "Plan", href: "/plan", sectionId: "" },
  { key: "commitments", label: "Commitments", href: "/commitments", sectionId: "" },
  { key: "calibration", label: "Calibration", href: "/calibration", sectionId: "" },
  { key: "ai-logs", label: "AI Logs", href: "/ai-logs", sectionId: "" },
  { key: "validation", label: "Validation", href: "/validation", sectionId: "" },
] as const;

const OPERATIONAL_NAV_ITEMS = [
  { key: "home", label: "Home", href: "/", sectionId: "" },
  { key: "tracker", label: "Tracker", href: "/tracker", sectionId: "tracker" },
  { key: "analytics", label: "Analytics", href: "/analytics", sectionId: "analytics" },
  { key: "simulator", label: "Simulator", href: "/simulator", sectionId: "simulator" },
  { key: "payloads", label: "Payloads", href: "/payloads", sectionId: "payloads" },
  { key: "products", label: "Products", href: "/products", sectionId: "products" },
  { key: "plan", label: "Plan", href: "/plan", sectionId: "plan" },
  { key: "commitments", label: "Commitments", href: "/commitments", sectionId: "commitments" },
  { key: "calibration", label: "Calibration", href: "/calibration", sectionId: "calibration" },
  { key: "ai-logs", label: "AI Logs", href: "/ai-logs", sectionId: "ai-logs" },
  { key: "validation", label: "Validation", href: "/validation", sectionId: "validation" },
] as const;

const ACTIVE_KEY_BY_SECTION: Record<string, string> = {
  home: "home",
  solutions: "solutions",
  why: "about",
  insights: "insights",
};

function Logo() {
  return (
    <span className="logo" aria-label="ORBIQT home">
      <Image
        className="logo-image"
        src="/orbiqt-logo.png"
        alt="ORBIQT"
        width={2172}
        height={724}
        priority
      />
    </span>
  );
}

export default function Navbar() {
  const pathname = usePathname();
  const headerRef = useRef<HTMLElement | null>(null);
  const menuButtonRef = useRef<HTMLButtonElement | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const routeKey = ({ "/analytics": "analytics", "/tracker": "tracker", "/simulator": "simulator", "/payloads": "payloads", "/products": "products", "/plan": "plan", "/commitments": "commitments", "/calibration": "calibration", "/ai-logs": "ai-logs", "/validation": "validation" } as Record<string, string>)[pathname] ?? "home";
  const [activeKey, setActiveKey] = useState(routeKey);
  const isOperationalRoute = pathname === "/analytics" || pathname === "/tracker" || pathname === "/simulator" || pathname === "/payloads" || pathname === "/products" || pathname === "/plan" || pathname === "/commitments" || pathname === "/calibration" || pathname === "/ai-logs" || pathname === "/validation";
  const navItems = isOperationalRoute ? OPERATIONAL_NAV_ITEMS : NAV_ITEMS;

  useEffect(() => {
    if (isOperationalRoute) {
      const timer = window.setTimeout(() => setActiveKey(routeKey), 0);
      return () => window.clearTimeout(timer);
    }

    const sections = [...new Set(NAV_ITEMS.map((item) => item.sectionId))]
      .map((id) => document.getElementById(id))
      .filter((section): section is HTMLElement => Boolean(section));

    if (!sections.length) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const visibleSection = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];

        if (visibleSection) {
          setActiveKey(ACTIVE_KEY_BY_SECTION[visibleSection.target.id] ?? "home");
        }
      },
      { rootMargin: "-24% 0px -58% 0px", threshold: [0.1, 0.35, 0.7] },
    );

    sections.forEach((section) => observer.observe(section));
    return () => observer.disconnect();
  }, [isOperationalRoute, pathname, routeKey]);

  useEffect(() => {
    if (!menuOpen) return;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMenuOpen(false);
        menuButtonRef.current?.focus();
      }
    };

    const closeOnOutsidePress = (event: PointerEvent) => {
      if (headerRef.current && !headerRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
        menuButtonRef.current?.focus();
      }
    };

    document.addEventListener("keydown", closeOnEscape);
    document.addEventListener("pointerdown", closeOnOutsidePress);

    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", closeOnEscape);
      document.removeEventListener("pointerdown", closeOnOutsidePress);
    };
  }, [menuOpen]);

  const handleNavigation = (key: string) => {
    setActiveKey(key);
    setMenuOpen(false);
  };

  return (
    <header className="site-header" ref={headerRef}>
      <nav className="site-nav site-shell" aria-label="Primary navigation">
        <a className="logo-link" href={isOperationalRoute ? "/" : "#top"} onClick={() => handleNavigation("home")}>
          <Logo />
        </a>

        <div className="navlinks" aria-label="Primary navigation links">
          {navItems.map((item) => (
            <a
              className={activeKey === item.key ? "active" : undefined}
              href={item.href}
              aria-current={activeKey === item.key ? "page" : undefined}
              key={item.key}
              onClick={() => handleNavigation(item.key)}
            >
              {item.label}
            </a>
          ))}
        </div>

        <div className="actions">
          <SpecularButton
            href={isOperationalRoute ? "/#signin" : "#signin"}
            size="sm"
            className="nav-specular nav-specular-signin"
            tint="#ffffff"
            tintOpacity={0.14}
            blur={10}
            lineColor="#f2791b"
            baseColor="#4b4f4c"
            intensity={1.1}
          >
            Sign in
          </SpecularButton>
          <SpecularButton
            href={isOperationalRoute ? "/#cta" : "#cta"}
            size="sm"
            className="nav-specular nav-specular-cta"
            tint="#f2791b"
            tintOpacity={0.98}
            blur={8}
            lineColor="#fff1d6"
            baseColor="#bc5312"
            intensity={1.2}
          >
            Book a Demo
          </SpecularButton>
        </div>

        <button
          ref={menuButtonRef}
          className="mobile-menu-button"
          type="button"
          aria-controls="mobile-nav"
          aria-expanded={menuOpen}
          aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
          onClick={() => setMenuOpen((open) => !open)}
        >
          {menuOpen ? <X aria-hidden="true" size={19} strokeWidth={1.8} /> : <Menu aria-hidden="true" size={19} strokeWidth={1.8} />}
        </button>
      </nav>

      {menuOpen && (
        <div id="mobile-nav" className="mobile-nav-panel" aria-label="Mobile navigation">
          <div className="mobile-navlinks">
            {navItems.map((item) => (
              <a
                className={activeKey === item.key ? "active" : undefined}
                href={item.href}
                aria-current={activeKey === item.key ? "page" : undefined}
                key={item.key}
                onClick={() => handleNavigation(item.key)}
              >
                {item.label}
              </a>
            ))}
          </div>
          <div className="mobile-actions">
            <SpecularButton
              href={isOperationalRoute ? "/#signin" : "#signin"}
              size="sm"
              className="nav-specular nav-specular-signin"
              tint="#ffffff"
              tintOpacity={0.14}
              blur={10}
              lineColor="#f2791b"
              baseColor="#4b4f4c"
              intensity={1.1}
              onClick={() => setMenuOpen(false)}
            >
              Sign in
            </SpecularButton>
            <SpecularButton
              href={isOperationalRoute ? "/#cta" : "#cta"}
              size="sm"
              className="nav-specular nav-specular-cta"
              tint="#f2791b"
              tintOpacity={0.98}
              blur={8}
              lineColor="#fff1d6"
              baseColor="#bc5312"
              intensity={1.2}
              onClick={() => setMenuOpen(false)}
            >
              Book a Demo
            </SpecularButton>
          </div>
        </div>
      )}
    </header>
  );
}
