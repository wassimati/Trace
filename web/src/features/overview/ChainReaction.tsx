import './chainReaction.css'

/**
 * Small illustration of the T-07 story on a graphite band: the failure spreads along the route
 * (amber), then the recovery lights up (sage): shipment SH-21 rides route L-14 to South Hub and
 * continues on route L-30 to East Clinic, as in the engine's plan. Every id is written with what
 * it is ("Truck T-07", "Route L-12") and places by name, so nobody needs to know the codes.
 * Decorative: the text beside it tells the story, so screen readers get one short description.
 */
export function ChainReaction() {
  // Delays (s) stagger the 9 s cycle so the lights travel left to right.
  const d = (s: number) => ({ animationDelay: `${s}s` })
  return (
    <svg
      viewBox="0 0 440 256"
      role="img"
      aria-label="Illustration: truck T-07 fails at 08:20, the delay spreads along route L-12 to South Hub and along route L-30 to East Clinic, so shipment SH-21 is late; then TRACE's fix sends SH-21 on route L-14 from North Hub to South Hub, and it continues on route L-30 to East Clinic."
      className="h-auto w-full rounded-md bg-graphite"
    >
      <g fill="none" strokeWidth="3" strokeLinecap="round">
        {/* disruption path: truck T-07 → route L-12 → South Hub */}
        <path className="cr-line cr-disrupt" style={d(0.4)} d="M62 80 H170" />
        {/* route L-30 and the delivery: amber with the delay, sage once SH-21 arrives through L-14 */}
        <path className="cr-line cr-turn" style={d(1.0)} d="M194 80 H282" />
        <path className="cr-line cr-turn" style={d(1.6)} d="M306 80 Q350 80 360 114" />
        {/* recovery: route L-14 from North Hub to South Hub, one continuous path */}
        <path className="cr-line cr-recover" style={d(0.2)} d="M62 186 H170 Q182 186 182 92" strokeDasharray="6 6" />
      </g>

      <g strokeWidth="3">
        <circle className="cr-node cr-disrupt" style={d(0)} cx="50" cy="80" r="12" />
        <circle className="cr-node cr-disrupt" style={d(1.2)} cx="182" cy="80" r="10" />
        <circle className="cr-node cr-turn" style={d(1.8)} cx="294" cy="80" r="10" />
        <circle className="cr-node cr-late" cx="364" cy="128" r="12" />
        <circle className="cr-node cr-recover" style={d(0)} cx="50" cy="186" r="10" />
      </g>

      <g fontSize="11" fill="var(--trace-on-graphite-muted)">
        <text x="50" y="44" textAnchor="middle" fontWeight="600" fill="var(--trace-on-graphite)">Truck T-07</text>
        <text x="50" y="58" textAnchor="middle">fridge truck</text>
        <text x="50" y="110" textAnchor="middle">breaks down</text>
        <text x="50" y="124" textAnchor="middle" className="font-mono">08:20</text>
        <text x="116" y="72" textAnchor="middle">Route L-12</text>
        <text x="182" y="58" textAnchor="middle">South Hub</text>
        <text x="238" y="72" textAnchor="middle">Route L-30</text>
        <text x="294" y="58" textAnchor="middle">East Clinic</text>
        <text x="364" y="160" textAnchor="middle" fontWeight="600" fill="var(--trace-on-graphite)">Shipment SH-21</text>
        <text x="364" y="174" textAnchor="middle">cold, for East Clinic</text>
        <text x="116" y="178" textAnchor="middle">Route L-14</text>
        <text x="50" y="214" textAnchor="middle">North Hub</text>
      </g>

      {/* legend: what the colours mean */}
      <g fontSize="10" fill="var(--trace-on-graphite-muted)" strokeWidth="3" strokeLinecap="round">
        <line x1="214" y1="236" x2="234" y2="236" stroke="var(--trace-disruption-line)" />
        <text x="240" y="240">delay spreads</text>
        <line x1="322" y1="236" x2="342" y2="236" stroke="var(--trace-recovery-line)" strokeDasharray="6 6" />
        <text x="348" y="240">TRACE's fix</text>
      </g>
    </svg>
  )
}
