import Image from "next/image";

export default function BetaFooter() {
  return (
    <footer className="site-shell" data-scroll-reveal="up" data-scroll-delay="80">
      <div className="flogo">
        <span className="logo" aria-label="ORBIQT">
          <Image className="logo-image" src="/orbiqt-logo.png" alt="ORBIQT" width={2172} height={724} />
        </span>
        <p>Predicting connections.<br />Powering missions.</p>
        <div className="copyright">© 2025 ORBIQT. All rights reserved.</div>
      </div>
      <div>
        <h4>Company</h4>
        <a href="#why">About Us</a>
        <a href="#">Careers</a>
        <a href="#">Blog</a>
        <a href="#cta">Contact</a>
      </div>
      <div>
        <h4>Solutions</h4>
        <a href="#solutions">Pass Predictor</a>
        <a href="#solutions">Link Quality Forecaster</a>
        <a href="#solutions">Ground Station Optimizer</a>
        <a href="#solutions">Integrations</a>
      </div>
      <div>
        <h4>Resources</h4>
        <a href="#">Documentation</a>
        <a href="#">API</a>
        <a href="#">Support</a>
        <a href="#">Status</a>
      </div>
      <div className="newsletter">
        <h4>Stay Connected</h4>
        <p>Get the latest updates<br />and insights.</p>
        <div className="input" role="presentation">Enter your email <span aria-hidden="true">→</span></div>
        <div className="social" aria-label="Social links">
          <span>in</span><span>♥</span><span>◔</span><span>◎</span>
        </div>
        <div className="policy">
          <a href="#">Privacy Policy</a>
          <a href="#">Terms of Service</a>
        </div>
      </div>
    </footer>
  );
}
