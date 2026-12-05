import './chainReaction.css'

/**
 * Small illustration of the T-07 story on a graphite band: the failure spreads along the route
 * (amber), then the recovery lights up (sage): SH-21 rides L-14 to the X-dock and continues on
 * L-30 to the clinic, as in the engine's plan. Decorative: the text beside it tells the story,
 * so screen readers get one short description.
 */
export function ChainReaction() {
  // Delays (s) stagger the 9 s cycle so the lights travel left to right.
  const d = (s: number) => ({ animationDelay: `${s}s` })
  return (
    <svg
      viewBox="0 0 360 200"
      role="img"
      aria-label="Illustration: truck T-07 fails at 08:20, the delay spreads along route L-12 to the X-dock and along route L-30 to the clinic, so shipment SH-21 is late; then SH-21 travels on route L-14 from North to the X-dock and continues on L-30 to the clinic."
      className="h-auto w-full rounded-md bg-graphite"
    >
      <g fill="none" strokeWidth="3" strokeLinecap="round">
        {/* disruption path: T-07 → L-12 → hub → L-30 → SH-21 */}
        <path className="cr-line cr-disrupt" style={d(0.4)} d="M52 70 H140" />
        {/* L-30 and the delivery: amber with the delay, sage once SH-21 arrives through L-14 */}
        <path className="cr-line cr-turn" style={d(1.0)} d="M164 70 H232" />
        <path className="cr-line cr-turn" style={d(1.6)} d="M256 70 Q290 70 300 100" />
        {/* recovery route: L-14 from North to the X-dock, one continuous path */}
        <path className="cr-line cr-recover" style={d(0.2)} d="M52 150 H140 Q152 150 152 82" strokeDasharray="6 6" />
      </g>

      <g strokeWidth="3">
        <circle className="cr-node cr-disrupt" style={d(0)} cx="40" cy="70" r="12" />
        <circle className="cr-node cr-disrupt" style={d(1.2)} cx="152" cy="70" r="10" />
        <circle className="cr-node cr-turn" style={d(1.8)} cx="244" cy="70" r="10" />
        <circle className="cr-node cr-late" cx="304" cy="112" r="12" />
        <circle className="cr-node cr-recover" style={d(0)} cx="40" cy="150" r="10" />
      </g>

      <g className="font-mono" fontSize="11" fill="var(--trace-on-graphite-muted)">
        <text x="40" y="44" textAnchor="middle" fill="var(--trace-on-graphite)">T-07</text>
        <text x="96" y="62" textAnchor="middle">L-12</text>
        <text x="152" y="48" textAnchor="middle">X-dock</text>
        <text x="200" y="62" textAnchor="middle">L-30</text>
        <text x="244" y="48" textAnchor="middle">Clinic</text>
        <text x="304" y="142" textAnchor="middle" fill="var(--trace-on-graphite)">SH-21</text>
        <text x="96" y="172" textAnchor="middle">L-14</text>
        <text x="40" y="180" textAnchor="middle">North</text>
        <text x="40" y="96" textAnchor="middle">08:20</text>
      </g>
    </svg>
  )
}
