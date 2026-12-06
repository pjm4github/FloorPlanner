import QtQuick
import QtQuick3D
import QtQuick3D.Helpers

Item {
    id: root
    focus: true

    // 0328 (3D-camera PHASE 2): the view becomes a CONTROLLER. The machinery
    // below is inert unless this is a first-person view that can walk
    // (cfg.walk) and the user has CAPTURED it (walkBridge.captured) by clicking
    // the view; Esc releases. Input is Option B: QML hands Python the key/mouse
    // DELTAS (walkBridge.step), Python integrates them and moves the plan
    // camera, and fpCamera stays bound to `pose` (which the write-back re-feeds).
    // Moving only in the plane keeps the eye at 65in by construction (C1).
    property bool walking: cfg.walk && walkBridge.captured
    property real stepIn: 3.0              // plan inches per tick, walking
    property real runIn: 8.0               // Shift = run
    property real yawStep: 2.5             // degrees per tick, Q/E turn
    property real lookSens: 0.15           // degrees per pixel, mouse-look
    property bool keyW: false
    property bool keyA: false
    property bool keyS: false
    property bool keyD: false
    property bool keyQ: false
    property bool keyE: false
    property bool keyShift: false

    // 0425+: report the ACTIVE camera's world position to Python, which keeps
    // the light fixtures nearest the view lit (Qt Quick 3D renders only ~15
    // lights at once, far fewer than a big house has). Quantised to ~4 ft cells
    // so only a real move re-picks; `lightBudget` is inert for a plan under the
    // cap, so this is free there. `scenePosition` tracks the orbit/walk/zoom.
    readonly property vector3d camEye: (cfg.firstPerson ? fpCamera : orbitCamera).scenePosition
    readonly property int eyeCellX: Math.round(camEye.x / 48)
    readonly property int eyeCellY: Math.round(camEye.y / 48)
    readonly property int eyeCellZ: Math.round(camEye.z / 48)
    function reportEye() {
        if (typeof lightBudget !== "undefined" && lightBudget)
            lightBudget.eye(camEye.x, camEye.y, camEye.z);
    }
    onEyeCellXChanged: reportEye()
    onEyeCellYChanged: reportEye()
    onEyeCellZChanged: reportEye()
    Component.onCompleted: Qt.callLater(reportEye)

    onWalkingChanged: if (!walking) {       // drop every held key on release
        keyW = false; keyA = false; keyS = false; keyD = false;
        keyQ = false; keyE = false; keyShift = false;
    }

    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Escape && walkBridge.captured) {
            walkBridge.release(); event.accepted = true; return;
        }
        if (!root.walking) return;
        switch (event.key) {
        case Qt.Key_W: root.keyW = true; event.accepted = true; break;
        case Qt.Key_A: root.keyA = true; event.accepted = true; break;
        case Qt.Key_S: root.keyS = true; event.accepted = true; break;
        case Qt.Key_D: root.keyD = true; event.accepted = true; break;
        case Qt.Key_Q: root.keyQ = true; event.accepted = true; break;
        case Qt.Key_E: root.keyE = true; event.accepted = true; break;
        case Qt.Key_Shift: root.keyShift = true; event.accepted = true; break;
        }
    }
    Keys.onReleased: (event) => {
        switch (event.key) {
        case Qt.Key_W: root.keyW = false; event.accepted = true; break;
        case Qt.Key_A: root.keyA = false; event.accepted = true; break;
        case Qt.Key_S: root.keyS = false; event.accepted = true; break;
        case Qt.Key_D: root.keyD = false; event.accepted = true; break;
        case Qt.Key_Q: root.keyQ = false; event.accepted = true; break;
        case Qt.Key_E: root.keyE = false; event.accepted = true; break;
        case Qt.Key_Shift: root.keyShift = false; event.accepted = true; break;
        }
    }

    // One bridge.step per tick while captured: WASD translate (camera-relative,
    // horizontal), Q/E yaw, Shift = run. The deltas integrate in Python.
    Timer {
        interval: 16; repeat: true; running: root.walking
        onTriggered: {
            var s = root.keyShift ? root.runIn : root.stepIn;
            var fwd = (root.keyW ? s : 0) - (root.keyS ? s : 0);
            var strafe = (root.keyD ? s : 0) - (root.keyA ? s : 0);
            var dyaw = (root.keyE ? root.yawStep : 0) - (root.keyQ ? root.yawStep : 0);
            if (fwd !== 0 || strafe !== 0 || dyaw !== 0)
                walkBridge.step(fwd, strafe, dyaw, 0);
        }
    }

    View3D {
        id: view
        anchors.fill: parent

        // The active camera: a first-person camera bound to the plan camera's
        // live pose, or the orbit camera about the model centre. The MODE is
        // fixed when the window opens (cfg.firstPerson); the POSE moves live.
        camera: cfg.firstPerson ? fpCamera : orbitCamera

        environment: SceneEnvironment {
            id: sceneEnv
            clearColor: sky.skyColor             // 3b: white day -> warm dusk -> night
            // 3c: the planetarium sky is a NATIVE SKYBOX (an equirectangular
            // light probe), not a mesh. It switches on only at night and the
            // probe's SOURCE is empty by day, so the texture never loads in the
            // plain 3D view. probeExposure rides sky.starBrightness (the dusk
            // fade); probeOrientation wheels it with sidereal time.
            property bool nightSky: sky.starBrightness > 0.01 && env.showStars
            backgroundMode: nightSky ? SceneEnvironment.SkyBox
                                     : SceneEnvironment.Color
            lightProbe: nightSky ? skyProbe : null
            probeExposure: Math.max(0.0, sky.starBrightness)
            probeOrientation: sky.domeEuler
            Texture {
                id: skyProbe
                source: sceneEnv.nightSky ? "sky_equirect.png" : ""
                mappingMode: Texture.LightProbe
            }
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.High
            // The whole reason to be here: two lines of ambient occlusion.
            aoEnabled: cfg.ao
            aoStrength: 75
            aoDistance: 30
            aoSoftness: 40
            tonemapMode: SceneEnvironment.TonemapModeLinear
        }

        Node {
            id: origin
            // a settable viewpoint (0252-report.md): the orbit's own two
            // angles and a zoom, each 0 / 1 for the home view -- what
            // `fp3dq.py --shot --yaw --pitch --zoom` sets, and what the
            // OrbitCameraController goes on changing by mouse
            eulerRotation.x: cfg.pitch
            eulerRotation.y: cfg.yaw
            // 0411: push the live orbit yaw to Python (the OrbitCameraController
            // keeps changing eulerRotation.y by mouse) so it can recompute which
            // exterior walls face the camera. Inert when orbitBridge has no
            // callback (CLI, a shot, the camera view).
            onEulerRotationChanged: if (typeof orbitBridge !== 'undefined' && orbitBridge) orbitBridge.yaw_changed(eulerRotation.y)
            PerspectiveCamera {
                id: orbitCamera
                z: cfg.distance * cfg.zoom
                y: cfg.distance * 0.45 * cfg.zoom
                clipNear: 1.0
                // clipFar MUST follow the live camera distance, not a fixed
                // multiple: the wheel-zoom controller drives the camera out past
                // a fixed far plane and the sun/moon (at distance*12) and clouds
                // (distance*9) then fall BEHIND it and vanish, while the sky
                // (a depth-less background) stays. Tracking the camera's own
                // distance keeps every sky body inside the frustum at any zoom.
                clipFar: Math.hypot(orbitCamera.y, orbitCamera.z) + cfg.distance * 14
                eulerRotation.x: -24
                fieldOfView: cfg.fov          // 60 for the view; a shot may narrow it
            }
        }

        // FIRST-PERSON camera: world-positioned (not on the orbit node), its
        // eye and aim bound to `pose`, which Python pushes live as the plan
        // camera moves (fp3dq.plan_to_qml_pose maps plan inches/aim -> QML).
        // A near plane close in, for standing inside a room.
        PerspectiveCamera {
            id: fpCamera
            position: Qt.vector3d(pose.eyeX, pose.eyeY, pose.eyeZ)
            eulerRotation: Qt.vector3d(pose.pitch, pose.yaw, 0)
            clipNear: 1.0
            // generous, so a sky body (sun/moon at distance*12) stays in frame
            // even standing at the far edge of the ground plane
            clipFar: cfg.distance * 26
            fieldOfView: cfg.fov
        }

        DirectionalLight {                       // key = the SUN by day, the MOON by night (3a/3b)
            eulerRotation.x: sun.pitch           // -altitude; driven live by the time of day
            eulerRotation.y: sun.yaw             // 180 - azimuth - north; default -35 (SW)
            brightness: sun.brightness           // ~0 below the horizon; dim & cool for the moon
            color: sky.keyColor                  // warm low sun / white noon / cool moonlight
            castsShadow: cfg.shadows && sun.brightness > 0.01
            shadowFactor: 65
            shadowMapQuality: Light.ShadowMapQualityHigh
            csmNumSplits: 2
        }
        DirectionalLight {                       // fill, no shadows -- dims at night (3b)
            eulerRotation.x: -12
            eulerRotation.y: 140
            brightness: 0.35 * sky.fillBrightness
        }
        DirectionalLight {                       // sky bounce from below -- dims at night (3b)
            eulerRotation.x: 80
            brightness: 0.18 * sky.fillBrightness
            // 3b: a daytime grass-green bounce that neutralises toward night, so
            // a moonlit scene reads cool, not olive. (keyColor is cool at night.)
            color: sky.fillBrightness > 0.5 ? "#d3e4b4" : "#c6cfd8"
        }

        // 3b: the MOON disc at its sky position, drawn at the current phase by
        // the moon_phase shader. The mount's +Z points at the moon (same aim as
        // the key light when the moon is the key), so a quad out along it sits
        // where the moonlight comes from; the 180 flip turns its face back to
        // the scene. Hidden by day / when the moon is down (sky.moonVisible).
        Node {
            visible: sky.moonVisible && env.showMoon
            eulerRotation.x: sky.moonPitch
            eulerRotation.y: sky.moonYaw
            readonly property real moonR: cfg.distance * 12.0
            Model {
                source: "#Rectangle"
                position: Qt.vector3d(0, 0, parent.moonR)
                eulerRotation.y: 180                 // face back toward the scene
                readonly property real ms: parent.moonR * 0.0009
                scale: Qt.vector3d(ms, ms, ms)
                castsShadows: false
                receivesShadows: false
                materials: CustomMaterial {
                    shadingMode: CustomMaterial.Unlit
                    cullMode: Material.NoCulling
                    sourceBlend: CustomMaterial.SrcAlpha
                    destinationBlend: CustomMaterial.OneMinusSrcAlpha
                    property real moonFraction: sky.moonFraction
                    property real moonLimb: sky.moonLimb
                    property color moonColor: "#f4f1e6"
                    fragmentShader: "moon_phase.frag"
                }
            }
        }

        // env: the SUN ORB in the day sky -- a solid glowing sphere at the sun's
        // true position (sky.sunPitch/sunYaw), orange low and bright warm-white
        // high (sky.sunColor), up from just below the horizon through the day. A
        // lit material with a black base + a strong emissive (the way the stars
        // and light fixtures glow); it blooms a little under the tonemap.
        Node {
            visible: sky.sunVisible && env.showSun
            eulerRotation.x: sky.sunPitch
            eulerRotation.y: sky.sunYaw
            readonly property real sunR: cfg.distance * 12.0
            Model {
                source: "#Sphere"
                position: Qt.vector3d(0, 0, parent.sunR)
                readonly property real ss: parent.sunR * 0.0007   // a quarter: a disc, not a bauble
                scale: Qt.vector3d(ss, ss, ss)
                castsShadows: false
                receivesShadows: false
                materials: PrincipledMaterial {
                    // *1.6 keeps a LOW sun orange (only red clips) while a HIGH
                    // sun still burns to white; a black base so the glow is the
                    // whole orb.
                    baseColor: "#000000"
                    emissiveFactor: Qt.vector3d(sky.sunColor.r * 1.6,
                                                sky.sunColor.g * 1.6,
                                                sky.sunColor.b * 1.6)
                }
            }
        }

        // The plan's own light fixtures (0333 §3). One node per entry in the
        // lists Python fills from `model.lights`; both lists are empty when the
        // plan has no lights, so the scene is then exactly the three
        // directional lights above. NONE of these cast shadows to start with
        // (0333 §3.2): a shadow-casting point light needs a six-face cube map
        // every frame, the expensive part -- held off until Patrick has walked
        // a lit plan and can say it is worth the cost.
        Repeater3D {
            model: planPointLights
            PointLight {
                position: modelData.position
                color: modelData.color
                brightness: modelData.brightness
                castsShadow: false
            }
        }
        Repeater3D {
            model: planSpotLights
            SpotLight {
                position: modelData.position
                eulerRotation.x: -90          // aim straight DOWN (0333 §3)
                color: modelData.color
                brightness: modelData.brightness
                coneAngle: modelData.coneDeg
                innerConeAngle: modelData.coneDeg * 0.7
                castsShadow: false
            }
        }

        // Env-A: the GROUND. A large flat plane at floor level with prairie
        // grass tiled across it, lit by the key light (sun/moon) and catching
        // the house's shadow. Present in every 3D view (dollhouse, 3D, walk),
        // so the plan sits on terrain that reaches a horizon against the sky.
        // On/off is the Repeater COUNT (create-or-not), never the Model's own
        // `visible`: a large textured plane BUILT `visible: false` -- which a
        // dollhouse rebuild would do with the Ground switch off -- crashes
        // teardown (see the glitter's note). Default on, so it is built and drawn.
        Repeater3D {
            model: env.showGround ? 1 : 0
            Model {
                id: groundPlane
                source: "#Rectangle"
                eulerRotation.x: -90                     // lie flat, normal up (+y)
                readonly property real gs: cfg.distance * 0.12   // half-extent ~ distance*6
                scale: Qt.vector3d(gs, gs, 1)
                position: Qt.vector3d(0, cfg.groundY, 0) // 8in below the L1 floor
                castsShadows: false
                receivesShadows: cfg.shadows
                materials: PrincipledMaterial {
                    roughness: 0.95
                    metalness: 0.0
                    // env: prairie green in summer, smooth white snow in winter
                    baseColorMap: Texture {
                        source: sky.snow ? "grass_winter.png" : "grass_summer.png"
                        tilingModeHorizontal: Texture.Repeat
                        tilingModeVertical: Texture.Repeat
                        scaleU: groundPlane.gs * 1.1     // ~80in grass tiles
                        scaleV: groundPlane.gs * 1.1
                    }
                }
            }
        }

        // env: MOON GLITTER -- a sparse cool-white sparkle over the ground, read
        // as moonlight glinting off dew/frost. Two hard constraints shaped this,
        // both learned from teardown crashes (0xC0000409 in the next widget/
        // window to build):
        //
        //  1. IT MUST STAY IN THE OPAQUE PASS, and must DRAW at build time. A big
        //     textured ground-overlay plane that is TRANSPARENT (`alphaMode:
        //     Blend`, or `opacity < 1`) or HIDDEN (`visible: false`, an empty/
        //     alpha-discarded texture) when the widget is BUILT crashes on
        //     teardown. So the sparkle is ALPHA-TESTED (`Mask`, an opaque-pass
        //     cut-out) and the Model always draws; the on/off switch is a
        //     Repeater3D COUNT (0 or 1 -- create-or-not, like the clouds'
        //     `model`), never a visibility/opacity binding.
        //  2. NIGHT-ONLY IS A COLOUR SWAP, not visibility. The specks are
        //     cool-white when the moon is up and grass-toned otherwise, so by day
        //     (and on moonless nights) they sink into the lawn and read as
        //     nothing. baseColor is a SAFE binding on an always-drawing Model;
        //     that is what gives "only when the moon is out" with no build-time-
        //     hidden state to crash.
        Repeater3D {
            model: env.showGlitter ? 1 : 0
            Node {
                visible: true
                Model {
                    id: glitterPlane
                    source: "#Rectangle"
                    eulerRotation.x: -90
                    readonly property real gls: cfg.distance * 0.12
                    scale: Qt.vector3d(gls, gls, 1)
                    position: Qt.vector3d(0, cfg.groundY + 0.5, 0)   // just above the grass
                    castsShadows: false
                    receivesShadows: false
                    materials: PrincipledMaterial {
                        lighting: PrincipledMaterial.NoLighting
                        baseColor: sky.moonVisible ? "#dcebff"
                                   : (sky.snow ? "#e9eef2" : "#3b5323")
                        alphaMode: PrincipledMaterial.Mask
                        alphaCutoff: 0.35
                        baseColorMap: Texture {
                            source: "glitter.png"
                            tilingModeHorizontal: Texture.Repeat
                            tilingModeVertical: Texture.Repeat
                            scaleU: glitterPlane.gls * 2.0
                            scaleV: glitterPlane.gls * 2.0
                        }
                    }
                }
            }
        }

        // env: light CUMULUS CLOUDS -- a scatter of soft white puffs (one
        // cloud_puff billboard each) at sky positions, facing the view centre so
        // they read as clouds from any orbit. Alpha-blended over the blue sky,
        // wider than tall (cumulus). A flat tiled plane read as a ceiling grid;
        // these do not (env).
        //
        // On/off is the Repeater COUNT, driven ONLY by the env switch -- a single,
        // user-paced count change, which is safe. It is NOT gated on the (fast,
        // continuously varying) daytime fill: letting the cloud count thrash
        // 16<->0 as the sun moves crashes teardown. The day->night FADE instead
        // rides the baseColor (always 16 billboards, always drawing) -- the puffs
        // just darken to ~black at night and vanish into the dark sky. A Blend
        // billboard that keeps DRAWING (never built hidden, never count-thrashed)
        // is safe; one built hidden or destroyed mid-fade is not (see glitter).
        Repeater3D {
            model: env.showClouds ? 16 : 0
            Node {
                // a deterministic pseudo-random sky spot from the index
                function _rnd(k) { var r = Math.abs(Math.sin((index + 1) * k) * 43758.5453); return r - Math.floor(r); }
                eulerRotation.x: -(18.0 + _rnd(12.9898) * 44.0)       // altitude 18..62
                eulerRotation.y: (index * 137.5 + _rnd(4.1414) * 40.0) % 360.0
                readonly property real cr: cfg.distance * 9.0
                Model {
                    id: cloudBillboard
                    source: "#Rectangle"
                    position: Qt.vector3d(0, 0, parent.cr)
                    eulerRotation.y: 180                               // face the centre
                    readonly property real sz: parent.cr * (0.0026 + parent._rnd(78.233) * 0.003)
                    scale: Qt.vector3d(sz, sz * 0.55, sz)             // cumulus: wide, low
                    castsShadows: false
                    receivesShadows: false
                    // night fade via COLOUR, not opacity/visibility/count: white
                    // by day, ~black at night so the puffs sink into the dark sky
                    readonly property real lum: Math.max(0.03, Math.min(1.0, (sky.fillBrightness - 0.2) * 1.6))
                    materials: PrincipledMaterial {
                        lighting: PrincipledMaterial.NoLighting
                        cullMode: Material.NoCulling
                        baseColor: Qt.rgba(cloudBillboard.lum, cloudBillboard.lum, cloudBillboard.lum * 1.02, 1.0)
                        alphaMode: PrincipledMaterial.Blend
                        baseColorMap: Texture { source: "clouds.png" }
                    }
                }
            }
        }

        Repeater3D {
            model: planMeshes
            Model {
                geometry: modelData.geom
                castsShadows: cfg.shadows
                receivesShadows: cfg.shadows
                // 0426+: pickable so a right-click can ray-hit a surface and
                // learn WHERE in the plan it landed, to toggle that room's lights
                pickable: true
                opacity: modelData.alpha
                materials: PrincipledMaterial {
                    baseColor: modelData.color
                    vertexColorsEnabled: true
                    roughness: modelData.roughness
                    metalness: modelData.metalness
                    // A light's lens glows its own colour so it reads as lit
                    // whatever the scene lighting does (0333 §3.4); every other
                    // mesh carries (0,0,0) here and is unaffected.
                    emissiveFactor: modelData.emissive
                    alphaMode: modelData.alpha < 1.0
                                 ? PrincipledMaterial.Blend
                                 : PrincipledMaterial.Opaque
                }
            }
        }
    }

    OrbitCameraController {
        anchors.fill: view
        origin: origin
        camera: orbitCamera
        enabled: !cfg.firstPerson          // the plan camera drives the first-person view
    }

    // 0426+: RIGHT-CLICK a room to toggle its lights. Right button only, so it
    // never touches the orbit controller (left-drag + wheel) or the walk capture
    // (left-click). `view.pick` casts a ray through the clicked pixel to the
    // nearest pickable surface; its scenePosition is the world hit point, which
    // the `roomLights` bridge inverts to a plan point and hands to Python. Inert
    // where the app wired no callback (CLI, a shot): the bridge just returns.
    MouseArea {
        anchors.fill: view
        acceptedButtons: Qt.RightButton
        onClicked: (mouse) => {
            if (typeof roomLights === "undefined" || !roomLights)
                return;
            var hit = view.pick(mouse.x, mouse.y);
            if (hit.objectHit)
                roomLights.toggle_at(hit.scenePosition.x,
                                     hit.scenePosition.y,
                                     hit.scenePosition.z);
        }
    }

    // 0328 (Phase 2): click to CAPTURE the walk (grab/hide the cursor, mouse-look
    // live); Esc releases (Keys.onPressed above). Enabled only on a walkable
    // first-person view, so the orbit view's own controller is untouched. While
    // captured, pointer motion is a mouse-look delta: yaw (writes back to the
    // plan camera) and view-local pitch.
    MouseArea {
        id: walkMouse
        anchors.fill: parent
        enabled: cfg.walk
        hoverEnabled: root.walking
        acceptedButtons: Qt.LeftButton
        cursorShape: root.walking ? Qt.BlankCursor : Qt.ArrowCursor
        property real lastX: 0
        property real lastY: 0
        property bool have: false
        onClicked: (mouse) => {
            if (!walkBridge.captured) {
                have = false;
                root.forceActiveFocus();       // WASD needs the keyboard focus
                walkBridge.capture();
            }
        }
        onPositionChanged: (mouse) => {
            if (!root.walking) { have = false; return; }
            if (have) {
                var dx = mouse.x - lastX;
                var dy = mouse.y - lastY;
                if (dx !== 0 || dy !== 0)      // dx -> yaw, dy -> view-local pitch
                    walkBridge.step(0, 0, dx * root.lookSens, -dy * root.lookSens);
            }
            lastX = mouse.x; lastY = mouse.y; have = true;
        }
    }

    Text {
        anchors { left: parent.left; bottom: parent.bottom; margins: 6 }
        color: "#98a0ac"
        font.pixelSize: 12
        text: cfg.status
    }

    // the walk hint: how to capture / release, only on a walkable view
    Text {
        visible: cfg.walk
        anchors { right: parent.right; bottom: parent.bottom; margins: 6 }
        color: "#98a0ac"
        font.pixelSize: 12
        text: root.walking ? "WASD move · Q/E turn · Shift run · mouse look · Esc release"
                           : "click to walk"
    }
}
