// Original art reused from the /design mock-up.
import './art.css';

export function CampusIllustration({ compact = false }: { compact?: boolean }) {
  return (
    <svg
      preserveAspectRatio="xMidYMid slice"
      className={compact ? 'art-campus' : 'art-campus'}
      viewBox="0 0 420 180"
      role="img"
      aria-label="은행나무와 전통 기와지붕이 있는 캠퍼스 일러스트"
    >
      <defs>
        <linearGradient id="art-sky" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#dfe9c5" />
          <stop offset="1" stopColor="#a9c99e" />
        </linearGradient>
        <linearGradient id="art-roof" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#31594b" />
          <stop offset="1" stopColor="#1d3e35" />
        </linearGradient>
      </defs>
      <rect width="420" height="180" rx="18" fill="url(#art-sky)" />
      <path d="M0 144 C100 116 190 132 260 116S360 106 420 126V180H0Z" fill="#8cb47e" />
      <path
        d="M0 162 C120 135 270 151 420 132"
        stroke="#edf0d8"
        strokeWidth="13"
        fill="none"
        opacity=".85"
      />
      <g transform="translate(105 40)">
        <path d="M0 54h206v55H0z" fill="#ead7b4" />
        <path d="M-14 54 103 4 220 54Z" fill="url(#art-roof)" />
        <path d="m-3 48 106-37 106 37" fill="none" stroke="#d4bf93" strokeWidth="4" />
        <path d="M13 32 103 1l90 31" fill="none" stroke="#183a32" strokeWidth="5" />
        <path
          d="M24 63v46M59 63v46M95 63v46M131 63v46M167 63v46"
          stroke="#b08f67"
          strokeWidth="5"
        />
        <path d="M84 109V81h39v28" fill="#8d604c" />
        <path d="M78 82h51" stroke="#59463b" strokeWidth="5" />
      </g>
      <g fill="#557d4d">
        <circle cx="65" cy="98" r="28" />
        <circle cx="50" cy="113" r="22" />
        <circle cx="355" cy="92" r="30" />
        <circle cx="382" cy="111" r="22" />
      </g>
      <g fill="#d8c36e">
        <circle cx="43" cy="80" r="5" />
        <circle cx="80" cy="84" r="4" />
        <circle cx="342" cy="70" r="5" />
        <circle cx="373" cy="81" r="4" />
        <circle cx="397" cy="95" r="4" />
      </g>
    </svg>
  );
}

export function Mascot() {
  return (
    <div className="cl-mascot" aria-label="캠퍼스 안내 로봇">
      <span className="mascot-antenna" />
      <span className="mascot-head">
        <i />
        <i />
        <b />
      </span>
      <span className="mascot-ear left" />
      <span className="mascot-ear right" />
      <span className="mascot-body">
        <i />
        <i />
      </span>
    </div>
  );
}
