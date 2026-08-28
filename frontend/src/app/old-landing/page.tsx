import {
  BarChart3,
  BrainCircuit,
  Building2,
  CircleCheck,
  Database,
  FlaskConical,
  Plane,
  RadioTower,
  Rocket,
  Satellite,
  ShieldCheck,
  type LucideIcon,
} from "lucide-react";
import Image from "next/image";
import SideRays from "@/components/SideRays";
import TiltedCard from "@/components/TiltedCard";
import SpecularButton from "@/components/SpecularButton";
import BorderGlow from "@/components/BorderGlow";
import SpotlightCard from "@/components/SpotlightCard";
import ShinyText from "@/components/ShinyText";
import ScrollStack, { ScrollStackItem } from "@/components/ScrollStack";
import GlassIcons from "@/components/GlassIcons";
import CardSwap, { Card } from "@/components/CardSwap";
import HeroTyping from "@/components/HeroTyping";
import type { Metadata } from "next";

// Superseded by the scroll landing page at "/". Kept reachable by URL only, and
// deliberately unlinked and unindexed.
export const metadata: Metadata = {
  title: "ORBIQT — Previous Landing",
  robots: { index: false, follow: false },
};

const FEATURES: Array<{ icon: LucideIcon; title: string; body: string }> = [
  {
    icon: CircleCheck,
    title: "Accurate Predictions",
    body: "High-fidelity models for signal availability and link performance.",
  },
  {
    icon: BarChart3,
    title: "Actionable Insights",
    body: "Make smarter decisions with clear, real-time forecasts.",
  },
  {
    icon: ShieldCheck,
    title: "Operational Reliability",
    body: "Built for critical operations that demand uptime.",
  },
];

const SOLUTIONS = [
  {
    number: "01",
    title: "CPSS FLEET SCHEDULING",
    body: "Run channel-predictive scheduling across the fleet with value, link, and duplicate-content decisions.",
  },
  {
    number: "02",
    title: "LIVE TRACKER",
    body: "Follow orbital position, pass context, and the next contact window from one mission view.",
  },
  {
    number: "03",
    title: "PASS ANALYTICS",
    body: "Find the best transmission minute and inspect the physical factors behind the decision.",
  },
  {
    number: "04",
    title: "PASS SIMULATOR",
    body: "Replay a pass minute by minute to see geometry, weather, SNR, and ranking change together.",
  },
  {
    number: "05",
    title: "PAYLOAD SCHEDULING",
    body: "Compare telemetry, imagery, and SAR windows before choosing the payload this pass should carry.",
  },
  {
    number: "06",
    title: "AI LOGS",
    body: "Review stored decisions, SHAP receipts, Gemini explanations, latency, and factual inference events.",
  },
  {
    number: "07",
    title: "MODEL VALIDATION",
    body: "Replay blind-test passes and compare predicted rankings with historical SNR evidence.",
  },
];

const STEPS: Array<{ number: string; title: string; body: string; icon: LucideIcon }> = [
  { number: "01", title: "Ingest", body: "We collect and process orbital and atmospheric data.", icon: Database },
  { number: "02", title: "Model", body: "Our AI models predict visibility and link performance.", icon: BrainCircuit },
  { number: "03", title: "Predict", body: "Get accurate forecasts for passes and signal quality.", icon: BarChart3 },
  { number: "04", title: "Act", body: "Use insights to plan, connect, and stay ahead.", icon: Rocket },
];

const AUDIENCES: Array<{ icon: LucideIcon; label: string; body: string }> = [
  { icon: Satellite, label: "Satellite Operators", body: "Plan every pass with clearer visibility." },
  { icon: RadioTower, label: "Ground Stations", body: "Schedule contacts with confidence." },
  { icon: Building2, label: "Defense & Gov", body: "Operate critical links with resilient data." },
  { icon: FlaskConical, label: "Research Teams", body: "Explore orbital signals with context." },
  { icon: Plane, label: "Maritime & Aviation", body: "Stay connected across moving coverage." },
];

function Logo() {
  return (
    <span className="logo" aria-label="ORBIQT home">
      <Image className="logo-image" src="/orbiqt-logo.png" alt="ORBIQT" width={2172} height={724} />
    </span>
  );
}

function Arrow() {
  return <span aria-hidden="true">→</span>;
}

function DishArtwork() {
  return <img className="dish" src="/Dish.png" alt="" aria-hidden="true" data-scroll-reveal="left" />;
}

function SatelliteArtwork() {
  return <img className="big-sat" src="/Sattelite_in_space.png" alt="" aria-hidden="true" data-scroll-reveal="right" />;
}

export default function Home() {
  return (
    <div className="orbiqt-page">
      <div className="page-rays" aria-hidden="true">
        <SideRays
          className="page-rays-canvas"
          speed={0.7}
          rayColor1="#eab308"
          rayColor2="#eab308"
          intensity={4}
          spread={2.1}
          origin="top-right"
          tilt={0}
          saturation={1.7}
          blend={0.72}
          falloff={1.1}
          opacity={1}
        />
      </div>
      <main id="top">
        <section id="home" className="hero site-shell" aria-labelledby="hero-title">
          <div className="hero-copy">
            <HeroTyping />
            <p>AI-powered satellite communication prediction and pass forecasting for a smarter, connected world.</p>
            <SpecularButton
              href="#solutions"
              size="sm"
              className="hero-specular"
              lineColor="#fff1d6"
              baseColor="#bc5312"
              intensity={1.2}
            >
              Explore Our Solutions <Arrow />
            </SpecularButton>
            <div className="trust"><i aria-hidden="true" />Trusted by operators and teams worldwide</div>
          </div>
          <div className="hero-art" aria-hidden="true">
            <div className="hero-earth" />
            <img className="hero-satellite" src="/hero_sat.png" alt="" />
          </div>
          <div className="signal-card" aria-label="Real-time prediction status">
            <TiltedCard
              className="signal-card-tilt"
              containerHeight="100%"
              containerWidth="100%"
              imageHeight="100%"
              imageWidth="100%"
              rotateAmplitude={8}
              scaleOnHover={1.04}
              showMobileWarning={false}
              showTooltip={false}
              displayOverlayContent
            >
            <div className="signal-card-content">
            <div className="signal-row"><strong>Real-time Prediction</strong><span className="live"><i aria-hidden="true" />Live</span></div>
            <div className="mini">● AOS</div>
            <div className="vis">Visibility Window</div>
            <div className="time">09:42 min</div>
            <svg className="spark" viewBox="0 0 60 26" aria-hidden="true" role="img" aria-label="Visibility signal waveform">
              <path className="spark-track" d="M0 15H7L11 15L14 7L18 23L22 15H29L33 15L37 10L40 18L43 15H50L54 15L57 4L60 15" />
              <path className="spark-pulse" d="M0 15H7L11 15L14 7L18 23L22 15H29L33 15L37 10L40 18L43 15H50L54 15L57 4L60 15" />
            </svg>
            </div>
            </TiltedCard>
          </div>
        </section>

        <section className="stats-shell site-shell" data-scroll-reveal="up" data-scroll-delay="80" aria-label="OrbiQT metrics">
          <BorderGlow
            className="stats-glow"
            edgeSensitivity={26}
            glowColor="28 95 55"
            backgroundColor="#131412"
            borderRadius={12}
            glowRadius={24}
            glowIntensity={0.7}
            coneSpread={30}
            colors={["#f2791b", "#ffbd65", "#eab308"]}
          >
            <SpotlightCard className="stats stats-spotlight" spotlightColor="rgba(242, 121, 27, 0.2)">
              <div className="stat">
                <div className="num metric-value" aria-label="99.6 percent"><ShinyText text="99.6%" className="metric-shine" speed={3.2} delay={0.8} color="#f5f3ee" shineColor="#ffd7a0" spread={100} direction="left" pauseOnHover /></div>
                <div className="lab">Prediction Accuracy</div>
              </div>
              <div className="stat">
                <div className="num metric-value" aria-label="50 thousand plus"><ShinyText text="50K+" className="metric-shine" speed={3.2} delay={0.8} color="#f5f3ee" shineColor="#ffd7a0" spread={100} direction="left" pauseOnHover /></div>
                <div className="lab">Passes Predicted Daily</div>
              </div>
              <div className="stat">
                <div className="num metric-value" aria-label="120 plus"><ShinyText text="120+" className="metric-shine" speed={3.2} delay={0.8} color="#f5f3ee" shineColor="#ffd7a0" spread={100} direction="left" pauseOnHover /></div>
                <div className="lab">Satellites Supported</div>
              </div>
              <div className="stat">
                <div className="num metric-value" aria-label="24 hours 7 days"><ShinyText text="24/7" className="metric-shine" speed={3.2} delay={0.8} color="#f5f3ee" shineColor="#ffd7a0" spread={100} direction="left" pauseOnHover /></div>
                <div className="lab">Global Coverage</div>
              </div>
            </SpotlightCard>
          </BorderGlow>
        </section>

        <section id="why" className="why site-shell" data-scroll-reveal="up" data-scroll-delay="80">
          <div className="why-top">
            <div data-scroll-reveal="left"><div className="eyebrow">WHY ORBIQT</div><h2 className="display">Turning orbital data<br />into operational<br />confidence<span className="dot">.</span></h2></div>
            <p className="why-copy" data-scroll-reveal="right">ORBIQT delivers accurate, real-time satellite communication predictions and pass forecasting solutions that empower ground stations, network operators, and mission teams.</p>
          </div>
          <div className="features">
            <div className="feature-track" aria-hidden="true"><span className="feature-track-progress" /></div>
            {FEATURES.map(({ icon: Icon, title, body }, index) => (
              <article className="feature" data-scroll-reveal="up" data-scroll-delay={index * 120} key={title}>
                <GlassIcons
                  className="feature-glass-icons"
                  items={[{ icon: <Icon aria-hidden="true" size={18} strokeWidth={1.6} />, color: "orange", label: title }]}
                />
                <div className="feature-copy"><h3>{title}</h3><p>{body}</p></div>
              </article>
            ))}
          </div>
        </section>

        <section id="solutions" className="solutions site-shell" data-scroll-reveal="up" data-scroll-delay="80">
          <div className="solutions-left" data-scroll-reveal="left"><div className="eyebrow">OUR SOLUTIONS</div><h2 className="display">Built for every link<br />that matters<span className="dot">.</span></h2></div>
          <div className="dish-glow" aria-hidden="true" /><div className="horizon" aria-hidden="true" />
          <DishArtwork />
          <div className="solution-list" data-scroll-reveal="right">
            <ScrollStack
              className="solution-stack"
              itemDistance={42}
              itemScale={0.025}
              itemStackDistance={34}
              stackPosition="18%"
              scaleEndPosition="8%"
              baseScale={0.94}
              rotationAmount={0}
              blurAmount={0}
              autoScroll
              autoScrollSpeed={36}
              autoScrollPause={1200}
              autoScrollLoop
              pauseOnHover={false}
            >
            {SOLUTIONS.map((solution) => (
              <ScrollStackItem itemClassName="sol" key={solution.number}>
                <SpotlightCard className="solution-card-surface" spotlightColor="rgba(242, 121, 27, 0.18)">
                <div className="n">{solution.number}</div><h3>{solution.title}</h3><p>{solution.body}</p><span className="arrow" aria-hidden="true">→</span>
                </SpotlightCard>
              </ScrollStackItem>
            ))}
            </ScrollStack>
          </div>
        </section>

        <section id="process" className="process" data-scroll-reveal="up" data-scroll-delay="80">
          <div className="site-shell process-inner">
            <div className="eyebrow">HOW IT WORKS</div><h2 className="display">From data to decisions<br />in four steps<span className="dot">.</span></h2>
            <div className="flow">
              {STEPS.map((step, index) => (
                <article className={`step step-${index + 1}`} data-scroll-reveal="up" data-scroll-delay={index * 110} key={step.number}>
                  <SpotlightCard className="process-step-card" spotlightColor="rgba(242, 121, 27, 0.16)">
                    <div className="step-card-head">
                      <div className="step-icon" aria-hidden="true"><step.icon size={18} strokeWidth={1.7} /></div>
                      <div className="stepnum">{step.number}</div>
                      <span className="step-label">ORBITAL FLOW</span>
                    </div>
                    <div className="step-copy"><h3>{step.title}</h3><p>{step.body}</p></div>
                  </SpotlightCard>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section id="insights" className="serve site-shell" data-scroll-reveal="up" data-scroll-delay="80">
          <div data-scroll-reveal="left"><div className="eyebrow">WHO WE SERVE</div><h2 className="display">Powering missions<br />across the globe<span className="dot">.</span></h2></div>
          <div className="audience-swap" data-scroll-reveal="right" aria-label="Industries and teams served by ORBIQT">
            <CardSwap
              width={390}
              height={228}
              cardDistance={30}
              verticalDistance={19}
              delay={2600}
              pauseOnHover
              skewAmount={2}
              easing="elastic"
            >
              {AUDIENCES.map(({ icon: Icon, label, body }, index) => (
                <Card customClass="audience-card" key={label}>
                  <div className="audience-card-top">
                    <div className="audience-card-icon" aria-hidden="true"><Icon size={21} strokeWidth={1.6} /></div>
                    <span className="audience-card-number">{String(index + 1).padStart(2, "0")}</span>
                    <span className="audience-card-status"><i /> ACTIVE</span>
                  </div>
                  <div className="audience-card-copy">
                    <h3>{label}</h3>
                    <p>{body}</p>
                  </div>
                  <span className="audience-card-orbit" aria-hidden="true" />
                </Card>
              ))}
            </CardSwap>
          </div>
        </section>

        <section id="cta" className="cta site-shell">
          <div className="orbitline" aria-hidden="true" />
          <div className="cta-copy" data-scroll-reveal="left"><h2 className="display">Ready to elevate your<br />satellite operations?</h2><p>Let&rsquo;s build a more connected tomorrow.</p><SpecularButton href="#top" size="sm" className="cta-specular" lineColor="#fff1d6" baseColor="#bc5312" intensity={1.2}>Book a Demo <Arrow /></SpecularButton></div>
          <SatelliteArtwork />
        </section>
      </main>

      <footer className="site-shell" data-scroll-reveal="up" data-scroll-delay="80">
        <div className="flogo"><Logo /><p>Predicting connections.<br />Powering missions.</p><div className="copyright">© 2025 ORBIQT. All rights reserved.</div></div>
        <div><h4>Company</h4><a href="#why">About Us</a><a href="#">Careers</a><a href="#">Blog</a><a href="#cta">Contact</a></div>
        <div><h4>Solutions</h4><a href="#solutions">Pass Predictor</a><a href="#solutions">Link Quality Forecaster</a><a href="#solutions">Ground Station Optimizer</a><a href="#solutions">Integrations</a></div>
        <div><h4>Resources</h4><a href="#">Documentation</a><a href="#">API</a><a href="#">Support</a><a href="#">Status</a></div>
        <div className="newsletter"><h4>Stay Connected</h4><p>Get the latest updates<br />and insights.</p><div className="input" role="presentation">Enter your email <span aria-hidden="true">→</span></div><div className="social" aria-label="Social links"><span>in</span><span>♥</span><span>◔</span><span>◎</span></div><div className="policy"><a href="#">Privacy Policy</a><a href="#">Terms of Service</a></div></div>
      </footer>
    </div>
  );
}
