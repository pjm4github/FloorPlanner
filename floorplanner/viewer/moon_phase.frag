// The moon disc, drawn at its current phase (phase 3b).
//
// A Qt Quick 3D CustomMaterial (Unlit) fragment snippet on a screen-facing
// quad. UV0 runs 0..1 across the quad; map it to -1..1 so the disc is the unit
// circle. `moonFraction` is the illuminated fraction (0 new .. 1 full) and
// `moonLimb` is the angle (degrees) the lit side faces. The terminator is the
// half-ellipse x = (1 - 2*fraction) * sqrt(1 - y^2): at fraction 0.5 it is the
// straight x = 0 (half lit), at 1 it is the left edge (all lit), at 0 the right
// edge (nothing lit). Lit where x >= that; the dark side keeps a faint
// earthshine glow so the whole disc still reads as round.
void MAIN()
{
    vec2 p = UV0 * 2.0 - 1.0;
    float a = radians(moonLimb);
    float s = sin(a);
    float c = cos(a);
    vec2 q = vec2(c * p.x + s * p.y, -s * p.x + c * p.y);  // rotate lit axis to +x
    float r2 = q.x * q.x + q.y * q.y;
    if (r2 > 1.0) {
        BASE_COLOR = vec4(0.0, 0.0, 0.0, 0.0);            // outside the disc
        return;
    }
    float xe = sqrt(max(0.0, 1.0 - q.y * q.y));           // right edge at this row
    float xt = (1.0 - 2.0 * moonFraction) * xe;           // terminator x
    float lit = step(xt, q.x);                            // 1 where x >= xt
    // The dark side keeps only a WHISPER of earthshine, so the phase reads
    // crisply (too much and every phase flattens into one gray disc).
    vec3 col = mix(moonColor.rgb * 0.05, moonColor.rgb, lit);
    float alpha = mix(0.08, 1.0, lit);
    float edge = smoothstep(1.0, 0.975, r2);              // soft rim
    BASE_COLOR = vec4(col, alpha * edge);
}
