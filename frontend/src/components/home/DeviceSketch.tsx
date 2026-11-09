import { useId } from 'react';

/** Static fallback when WebGL is unavailable. */
export function DeviceSketch() {
  const dots = 'device-dots-' + useId().replace(/:/g, '');
  return <svg className="device-sketch" viewBox="0 0 560 350" fill="none" aria-hidden="true" focusable="false">
    <defs><pattern id={dots} width="6" height="6" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".65" fill="currentColor" /></pattern></defs>
    <g className="device-constellation-lines" stroke="currentColor" strokeDasharray="2 5">
      <path d="M38 286H522M280 28V325M38 74H522M84 28V325M478 28V325" opacity=".23" />
      <path d="M138 224V281H280V224M280 281H432V197" opacity=".65" />
    </g>
    <g stroke="currentColor">
      <path d="M186 63H465V226H186Z" fill="var(--terminal-bg)" />
      <path d="M195 72H456V207H195Z" fill={'url(#' + dots + ')'} opacity=".55" />
      <path d="M307 226V243M343 226V243M286 244H364" />
      <path d="M198 220H218M451 219H453" />
    </g>
    <g stroke="currentColor">
      <path d="M54 130H115L124 139V271H54Z" fill="var(--terminal-bg)" />
      <path d="M62 148H116V248H62Z" fill={'url(#' + dots + ')'} opacity=".8" />
      <path d="M76 139H100M83 260H96" />
    </g>
    <g stroke="currentColor">
      <path d="M218 164H388V275H218Z" fill="var(--terminal-bg)" />
      <path d="M227 173H379V263H227Z" fill={'url(#' + dots + ')'} opacity=".6" />
      <path d="M218 275L202 289H404L388 275M276 282H329" />
    </g>
    <g stroke="currentColor">
      <path d="M418 248V216M494 248V216M408 248H504V278H408Z" fill="var(--terminal-bg)" />
      <path d="M416 255H497V270H416Z" fill={'url(#' + dots + ')'} opacity=".6" />
    </g>
    <g fill="currentColor" fontFamily="inherit" fontSize="10" letterSpacing="2">
      <text x="217" y="107">YOUR NETWORK.</text><text x="217" y="125">YOUR RULES.</text>
      <text x="266" y="225" fontSize="22" letterSpacing="-1">TEA_</text>
      <text x="66" y="203" letterSpacing="0" fontSize="12">[ T ]</text>
      <text x="455" y="45" fontSize="9">[ + ]</text>
    </g>
    <circle cx="280" cy="306" r="3" fill="currentColor" />
    <path d="M279 296V300M279 312V320" stroke="currentColor" />
  </svg>;
}
