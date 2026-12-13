import { memo, useId } from "react";

// Small, separate still lifes for the four tasks. IDs stay local even in the guide.
export function SceneIcon({ scene }: { scene: number }) {
  const uid = useId().replaceAll(":", "");
  const paint = (name: string) => "url(#" + uid + name + ")";
  const [shine, mid, deep] = [
    ["#8acaff", "#4179ff", "#2041db"],
    ["#7bedcd", "#16c3ac", "#00867e"],
    ["#ffad9d", "#ff616f", "#db2853"],
    ["#ffdd86", "#ffac36", "#ea7120"],
  ][scene - 1] ?? ["#baa1fb", "#8a69f9", "#7043d4"];
  return (
    <svg aria-hidden="true" viewBox="0 0 64 64" width="58" height="58" className="scene-icon">
      <defs>
        <linearGradient id={uid + "color"} x1=".18" y1="0" x2=".8" y2="1">
          <stop stopColor={shine} />
          <stop offset=".55" stopColor={mid} />
          <stop offset="1" stopColor={deep} />
        </linearGradient>
        <linearGradient id={uid + "white"} x1=".3" y1="0" x2=".6" y2="1">
          <stop stopColor="#fff" />
          <stop offset="1" stopColor={shine} />
        </linearGradient>
        <radialGradient id={uid + "shine"} cx=".35" cy=".06" r=".94">
          <stop stopColor="white" stopOpacity=".7" />
          <stop offset=".5" stopColor={shine} stopOpacity=".12" />
          <stop offset="1" stopColor={deep} stopOpacity=".38" />
        </radialGradient>
      </defs>
      <g strokeLinecap="round" strokeLinejoin="round">
        {scene === 1 ? (
          <>
            <g transform="rotate(-9 29 32)">
              <rect x="6" y="11" width="46" height="43" rx="9" fill={deep} />
              <rect x="6" y="8.5" width="46" height="43" rx="9" fill={paint("color")} />
              <path d="M6 22H52V43Q52 52 43 52H15Q6 52 6 43Z" fill={paint("white")} stroke="#a9cbff" />
              <path d="M7 22H51V42Q51 50 43 50H15Q7 50 7 42Z" fill="white" opacity=".58" />
              {[18, 39].map((x) => (
                <g key={x}>
                  <circle cx={x} cy="15" r="4" fill={deep} />
                  <path d={"M" + x + " 6v9"} stroke="white" strokeWidth="4" />
                </g>
              ))}
              {[15, 26, 37].map((x) => (
                <g key={x} fill={mid} opacity=".75">
                  <rect x={x} y="28" width="6" height="5.5" rx="1.4" />
                  <rect x={x} y="38" width="6" height="5.5" rx="1.4" />
                </g>
              ))}
            </g>
            <circle cx="47" cy="45" r="14" fill={paint("color")} stroke="#f3f8ff" strokeWidth="2" />
            <path d="M41 45H53M47 39V51" stroke="white" strokeWidth="3.6" />
          </>
        ) : scene === 2 ? (
          <>
            <g transform="rotate(8 30 32)">
              <circle cx="30" cy="32" r="24" fill={deep} />
              <circle cx="30" cy="30" r="24" fill={paint("color")} />
              <circle cx="30" cy="30" r="19.8" fill={paint("white")} stroke="#c8fff5" strokeWidth="1.6" />
              <circle cx="30" cy="30" r="18" fill="white" opacity=".76" />
              <path d="M30 17V30L21 35" stroke={deep} strokeWidth="3.6" fill="none" />
              <circle cx="30" cy="30" r="3.1" fill={mid} />
            </g>
            <path d="M35 49Q52 51 57 34L60 44M57 34L47 39" fill="none" stroke="white" strokeWidth="8" />
            <path
              d="M33 51Q52 53 57 34L60 44M57 34L47 39"
              fill="none"
              stroke={paint("color")}
              strokeWidth="5"
            />
          </>
        ) : scene === 3 ? (
          <g transform="rotate(-8 32 32)">
            <path
              id={uid + "heart"}
              d="M32 56C26 53 5 39 5 23C5 8 22 3 32 15C42 3 59 8 59 23C59 39 38 53 32 56Z"
              fill={paint("color")}
            />
            <path
              d="M32 56C26 53 5 39 5 23C5 8 22 3 32 15C42 3 59 8 59 23C59 39 38 53 32 56Z"
              fill={paint("shine")}
            />
            <path d="M11 22Q12 16 18 15" fill="none" stroke="white" strokeOpacity=".58" strokeWidth="3" />
            <path d="M6 32H20L25 24L31 41L38 20L43 32H58" fill="none" stroke="white" strokeWidth="3.8" />
          </g>
        ) : (
          <g transform="rotate(-7 32 32)">
            <path d="M25 12Q32 1 39 12L59 46Q64 56 52 56H12Q0 56 5 46Z" fill={deep} />
            <path d="M25 10Q32 0 39 10L59 44Q64 54 52 54H12Q0 54 5 44Z" fill={paint("color")} />
            <path d="M10 41L27 12Q31 6 35 10" stroke="#ffefad" strokeWidth="2" fill="none" />
            <path d="M28.5 23C28 18 36 18 35.5 23L34.5 35C34.2 38 29.8 38 29.5 35Z" fill="white" />
            <circle cx="32" cy="44" r="3.6" fill="white" />
          </g>
        )}
      </g>
    </svg>
  );
}

// A bundle of fine Bézier strands folds behind the voice mark. Only the mark
// responds to playback. The illustration never pretends to be measured audio.
export const Signal = memo(function Signal({ active = false }: { active?: boolean }) {
  return (
    <div className={"signal" + (active ? " responding" : "")} aria-hidden="true">
      <svg viewBox="0 0 640 204" preserveAspectRatio="none" className="ribbon">
        <defs>
          <linearGradient id="blue-thread">
            <stop stopColor="#b2d2ff" stopOpacity=".02" />
            <stop offset=".12" stopColor="#80bcff" stopOpacity=".68" />
            <stop offset=".32" stopColor="#355dff" />
            <stop offset=".54" stopColor="#5496ff" />
            <stop offset=".7" stopColor="#3868fc" />
            <stop offset=".92" stopColor="#9bafff" stopOpacity=".6" />
            <stop offset="1" stopColor="#98bdff" stopOpacity=".03" />
          </linearGradient>
          <linearGradient id="cyan-thread">
            <stop stopColor="#90ceff" stopOpacity="0" />
            <stop offset=".3" stopColor="#59d7ff" />
            <stop offset=".68" stopColor="#7683ff" />
            <stop offset="1" stopColor="#b5acff" stopOpacity="0" />
          </linearGradient>
        </defs>
        {Array.from({ length: 44 }, (_, i) => {
          const t = i / 43;
          return (
            <path
              key={i}
              d={`M-10 ${95 + 16 * t} C80 ${90 + 110 * t} 104 ${206 - 182 * t} 179 ${120 - 70 * t}
          S252 ${10 + 186 * t} 323 102 S434 ${14 + 168 * t} 481 ${80 + 59 * t} S566 ${175 - 140 * t} 650 ${100 + 8 * t}`}
              stroke="url(#blue-thread)"
              strokeWidth=".85"
              opacity={0.18 + 0.29 * t}
              fill="none"
            />
          );
        })}
        {Array.from({ length: 26 }, (_, i) => (
          <path
            key={i}
            fill="none"
            opacity=".38"
            strokeWidth=".85"
            stroke="url(#cyan-thread)"
            d={`M-5 105 C120 ${50 + i * 2} 122 ${65 + i * 5} 202 ${131 + i} S280 65 363 98 S452 ${115 - 4 * i} 518 ${82 + i} S594 160 650 99`}
          />
        ))}
      </svg>
      <div className="aura">
        <div className="orb">
          {[16, 32, 48, 27, 38, 18].map((height, i) => (
            <i key={i} style={{ height: height + "%", animationDelay: -i * 0.19 + "s" }} />
          ))}
        </div>
      </div>
    </div>
  );
});
