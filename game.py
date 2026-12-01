import json
import math
import os
import random
import sys
import time
from pathlib import Path

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:  # Persian shaping is optional
    arabic_reshaper = None
    get_display = None

IS_ANDROID = sys.platform == 'android' or hasattr(sys, 'getandroidapilevel')
TOUCH = IS_ANDROID or os.environ.get('CAPSULE_TOUCH') == '1'

from direct.showbase.ShowBase import ShowBase
from direct.gui.OnscreenText import OnscreenText
from direct.gui.DirectGui import DirectFrame, DirectButton, DGG
from panda3d.core import (
    AmbientLight, DirectionalLight, Vec3, Vec4, WindowProperties,
    TextNode, Fog, Point3, NodePath, Geom, GeomNode, GeomVertexData,
    GeomVertexFormat, GeomVertexWriter, GeomTriangles, Filename
)


def fa(text):
    """Shape + reorder Persian text so Panda3D draws it correctly."""
    if not text or arabic_reshaper is None or get_display is None:
        return text
    try:
        return '\n'.join(get_display(arabic_reshaper.reshape(line)) for line in str(text).split('\n'))
    except Exception:
        return text


class FaText(OnscreenText):
    """OnscreenText that shapes Persian text and uses the bundled font."""
    FONT = None

    def __init__(self, text='', **kw):
        if FaText.FONT is not None:
            kw.setdefault('font', FaText.FONT)
        self._building = True          # OnscreenText may call setText() itself
        super().__init__(text=fa(text), **kw)
        self._building = False

    def setText(self, text):
        super().setText(text if getattr(self, '_building', False) else fa(text))

ROOT = Path(__file__).resolve().parent.parent


def _save_path():
    if IS_ANDROID:
        for base in (os.environ.get('HOME'), os.environ.get('TMPDIR'), '/data/data'):
            if base and os.path.isdir(base) and os.access(base, os.W_OK):
                return Path(base) / 'capsule_savegame.json'
    return ROOT / 'savegame.json'


SAVE_PATH = _save_path()

DIFFICULTIES = [
    {'name': 'آسان', 'hp': 75, 'accuracy': .22, 'damage': 5, 'cooldown': 1.65, 'speed': 2.5},
    {'name': 'متوسط', 'hp': 100, 'accuracy': .34, 'damage': 8, 'cooldown': 1.25, 'speed': 3.0},
    {'name': 'سخت', 'hp': 125, 'accuracy': .46, 'damage': 11, 'cooldown': .95, 'speed': 3.5},
    {'name': 'خیلی سخت', 'hp': 155, 'accuracy': .58, 'damage': 14, 'cooldown': .72, 'speed': 4.0},
]
MISSIONS = [
    ('کاروانسرا: خط مقدم', 'پاکسازی میدان و رسیدن به دروازه کاخ', 0, 500),
    ('عملیات نجات', 'عملیات زمینی با تمرکز بر حفظ نیروها', 1, 750),
    ('نفوذ شبانه', 'نفوذ به پایگاه دشمن؛ دشمنان دقیق‌ترند', 2, 1000),
    ('گشت هوایی', 'گشت در محدوده هوایی و درگیری با دشمنان', 1, 900),
    ('رهگیری هوایی', 'ماموریت رهگیری با زمان محدود', 3, 1300),
    ('دفاع از ساحل', 'ماموریت دفاعی در محیط ساحلی شبیه‌سازی‌شده', 1, 850),
    ('نجات دریایی', 'ماموریت نجات؛ پاداش با حفظ جان', 2, 1100),
]
RANKS = [('Recruit', 0), ('Private', 250), ('Corporal', 700), ('Sergeant', 1400),
         ('Lieutenant', 2500), ('Captain', 4000), ('Major', 6000),
         ('Colonel', 9000), ('General', 13000)]
WEAPONS = {
    'M4 کاربین': {'mag': 30, 'reserve': 120, 'damage': 27, 'rate': .105, 'spread': .018, 'auto': True},
    'پیستول USP': {'mag': 12, 'reserve': 60, 'damage': 36, 'rate': .26, 'spread': .012, 'auto': False},
    'AK-47': {'mag': 30, 'reserve': 90, 'damage': 32, 'rate': .13, 'spread': .026, 'auto': True},
    'G3': {'mag': 20, 'reserve': 80, 'damage': 43, 'rate': .22, 'spread': .012, 'auto': False},
    'AWM': {'mag': 5, 'reserve': 25, 'damage': 100, 'rate': .9, 'spread': .004, 'auto': False},
    'Shotgun': {'mag': 8, 'reserve': 40, 'damage': 68, 'rate': .65, 'spread': .10, 'auto': False},
    'SMG': {'mag': 35, 'reserve': 140, 'damage': 19, 'rate': .075, 'spread': .035, 'auto': True},
    'RPG': {'mag': 1, 'reserve': 5, 'damage': 150, 'rate': 1.3, 'spread': .01, 'auto': False},
}
WEAPON_PRICES = {'AK-47': 1500, 'G3': 1200, 'AWM': 2600, 'Shotgun': 900, 'SMG': 1100, 'RPG': 2200}


class Soldier:
    def __init__(self, game, name, team, pos, is_player=False):
        self.game = game
        self.name = name
        self.team = team
        self.is_player = is_player
        self.hp = 100
        self.max_hp = 100
        self.alive = True
        self.cooldown = random.uniform(.2, 1.4)
        self.respawn = 0
        self.target = None
        self.think = 0
        self.node = game.make_soldier(team, is_player)
        self.node.setPos(*pos)
        self.phase = random.random() * 6.28
        self.kills = 0


class CapsuleStrike(ShowBase):
    def __init__(self):
        super().__init__()
        self.load_font()
        self.disableMouse()
        self.setBackgroundColor(.48, .62, .72, 1)
        props = WindowProperties()
        props.setTitle('Capsule Strike - Python Edition')
        props.setCursorHidden(not TOUCH)
        self.win.requestProperties(props)
        self.setFrameRateMeter(False)
        self.random = random.Random(7)
        self.started = False
        self.over = False
        self.center_msg_timer = 0.0
        self.player_deaths = 0
        self.paused_panel = None
        self.mobile_mode = False
        self.my_team = 1
        self.enemy_team = 2
        self.difficulty_index = 1
        self.diff = DIFFICULTIES[1]
        self.mission_index = 0
        self.round_number = 1
        self.round_time = 0
        self.round_end_wait = 0
        self.round_wins = [0, 0, 0]
        self.team_scores = [0, 0, 0]
        self.target_score = 10**9  # matches the HTML build's effectively elimination-based objective
        self.gate_open = False
        self.player = None
        self.allies = []
        self.enemies = []
        self.soldiers = []
        self.bullets = []
        self.keys = set()
        self.t_down = False; self.t_moved = False; self.t_hold = 0.0; self.t_path = 0.0
        self.t_last = (0.0, 0.0); self.t_fire = False
        self.yaw = 0.0
        self.pitch = 0.0
        self.mouse_sensitivity = 0.14
        self.mouse_captured = False
        self.crouching = False
        self.sprinting = False
        self.aiming = False
        self.fire_held = False
        self.fire_timer = 0
        self.reload_timer = 0
        self.current_weapon = 'M4 کاربین'
        self.weapon_state = {}
        self.money = 800
        self.armor = 0
        self.medkits = 1
        self.grenades = 2
        self.xp = 0
        self.credits = 800
        self.completed = []
        self.history = []
        self.owned = ['M4 کاربین', 'پیستول USP']
        self.upgrades = {'armor': 0, 'accuracy': 0, 'mag': 0}
        self.ledger = []
        self.settings = {'graphics': 'Medium', 'fps': 60, 'shadows': True, 'effects': True,
                         'camera': 100, 'ads': 75, 'gyro': False}
        self.load_save()
        for name, cfg in WEAPONS.items():
            self.weapon_state[name] = {'ammo': cfg['mag'], 'reserve': cfg['reserve']}
        self.world_root = self.render.attachNewNode('world')
        self.build_lighting()
        self.build_map()
        self.build_palace_gate()
        self.build_vehicle_props()
        self.build_ui()
        self.show_menu()
        self.accept('escape', self.escape_action)
        if TOUCH:
            self.accept('mouse1', self.touch_down)
            self.accept('mouse1-up', self.touch_up)
        else:
            self.accept('mouse1', self.begin_fire)
            self.accept('mouse1-up', self.end_fire)
            self.accept('mouse3', self.toggle_aim)
        self.accept('r', self.reload)
        self.accept('1', self.select_weapon, ['M4 کاربین'])
        self.accept('2', self.select_weapon, ['پیستول USP'])
        self.accept('3', self.select_weapon, ['AK-47'])
        self.accept('4', self.select_weapon, ['G3'])
        self.accept('5', self.select_weapon, ['AWM'])
        self.accept('6', self.select_weapon, ['Shotgun'])
        self.accept('7', self.select_weapon, ['SMG'])
        self.accept('8', self.select_weapon, ['RPG'])
        self.accept('shift', self.set_sprint, [True])
        self.accept('shift-up', self.set_sprint, [False])
        self.accept('c', self.toggle_crouch)
        self.accept('space', self.jump)
        self.accept('e', self.use_vehicle)
        self.accept('z', self.toggle_zoom)
        self.accept('b', self.toggle_fire_mode)
        self.accept('p', self.open_shop)
        self.accept('f1', self.open_panel, ['missions'])
        self.accept('f2', self.open_panel, ['settings'])
        self.accept('f3', self.open_panel, ['armory'])
        self.accept('f4', self.open_panel, ['inventory'])
        self.accept('f5', self.open_panel, ['rank'])
        self.accept('w', self.key_down, ['w']); self.accept('w-up', self.key_up, ['w'])
        self.accept('a', self.key_down, ['a']); self.accept('a-up', self.key_up, ['a'])
        self.accept('s', self.key_down, ['s']); self.accept('s-up', self.key_up, ['s'])
        self.accept('d', self.key_down, ['d']); self.accept('d-up', self.key_up, ['d'])
        self.taskMgr.add(self.update, 'game-update')

    def load_font(self):
        for path in ('fonts/Vazirmatn-Regular.ttf',
                     Filename.fromOsSpecific(str(ROOT / 'fonts' / 'Vazirmatn-Regular.ttf')).getFullpath()):
            try:
                font = self.loader.loadFont(path, okMissing=True)
            except Exception:
                font = None
            if font:
                FaText.FONT = font
                return

    def load_save(self):
        if not SAVE_PATH.exists():
            return
        try:
            data = json.loads(SAVE_PATH.read_text(encoding='utf-8'))
            self.credits = int(data.get('credits', 800)); self.money = self.credits
            self.xp = int(data.get('xp', 0)); self.completed = data.get('completed', [])
            self.mission_index = int(data.get('mission', 0)); self.history = data.get('history', [])
            self.owned = data.get('owned', self.owned); self.medkits = int(data.get('medkits', 1))
            self.grenades = int(data.get('grenades', 2)); self.armor = int(data.get('armor', 0))
            self.upgrades.update(data.get('upgrades', {})); self.ledger = data.get('ledger', [])
            self.settings.update(data.get('settings', {}))
        except Exception:
            pass

    def save_game(self):
        data = {'credits': self.credits, 'xp': self.xp, 'completed': self.completed,
                'mission': self.mission_index, 'history': self.history, 'owned': self.owned,
                'medkits': self.medkits, 'grenades': self.grenades, 'armor': self.armor,
                'upgrades': self.upgrades, 'ledger': self.ledger[-30:], 'settings': self.settings}
        try:
            SAVE_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        except Exception:
            pass

    def build_lighting(self):
        ambient = AmbientLight('ambient'); ambient.setColor(Vec4(.42, .43, .46, 1))
        self.render.setLight(self.render.attachNewNode(ambient))
        sun = DirectionalLight('sun'); sun.setColor(Vec4(1.0, .88, .68, 1))
        sun_np = self.render.attachNewNode(sun); sun_np.setHpr(-35, -55, 0)
        self.render.setLight(sun_np)
        fog = Fog('battlefield-fog'); fog.setColor(.68, .64, .54); fog.setExpDensity(.003)
        self.render.setFog(fog)
        if IS_ANDROID:
            self.render.setShaderAuto()

    def _proto(self, kind):
        cache = self.__dict__.setdefault('_protos', {})
        if kind in cache:
            return cache[kind]
        vdata = GeomVertexData(kind, GeomVertexFormat.getV3n3(), Geom.UHStatic)
        vw = GeomVertexWriter(vdata, 'vertex'); nw = GeomVertexWriter(vdata, 'normal')
        tris = GeomTriangles(Geom.UHStatic)
        pts_all = []

        def vert(p, n):
            vw.addData3(p); nw.addData3(n); pts_all.append(p)
            return len(pts_all) - 1

        def tri(a, b, c, outward):
            pa, pb, pc = pts_all[a], pts_all[b], pts_all[c]
            if (pb - pa).cross(pc - pa).dot(outward) < 0:
                b, c = c, b
            tris.addVertices(a, b, c)

        if kind == 'box':   # centred unit cube
            for n, u, v in [((1,0,0),(0,1,0),(0,0,1)), ((-1,0,0),(0,1,0),(0,0,1)),
                            ((0,1,0),(1,0,0),(0,0,1)), ((0,-1,0),(1,0,0),(0,0,1)),
                            ((0,0,1),(1,0,0),(0,1,0)), ((0,0,-1),(1,0,0),(0,1,0))]:
                n = Vec3(*n); u = Vec3(*u); v = Vec3(*v)
                ps = [n*.5 - u*.5 - v*.5, n*.5 + u*.5 - v*.5, n*.5 + u*.5 + v*.5, n*.5 - u*.5 + v*.5]
                ids = [vert(Vec3(p), n) for p in ps]
                tri(ids[0], ids[1], ids[2], n); tri(ids[0], ids[2], ids[3], n)
        else:               # unit sphere
            rings, segs = 10, 14
            for i in range(rings + 1):
                th = math.pi * i / rings
                for j in range(segs + 1):
                    ph = 2 * math.pi * j / segs
                    p = Vec3(math.sin(th)*math.cos(ph), math.sin(th)*math.sin(ph), math.cos(th))
                    vert(p, p)
            for i in range(rings):
                for j in range(segs):
                    a = i*(segs+1)+j; b = (i+1)*(segs+1)+j; c = (i+1)*(segs+1)+j+1; d = i*(segs+1)+j+1
                    tri(a, b, c, pts_all[a]+pts_all[b]+pts_all[c])
                    tri(a, c, d, pts_all[a]+pts_all[c]+pts_all[d])
        geom = Geom(vdata); geom.addPrimitive(tris)
        gn = GeomNode(kind); gn.addGeom(geom)
        cache[kind] = NodePath(gn)
        return cache[kind]

    def new_box(self):
        return self._proto('box').copyTo(self.render)

    def new_sphere(self):
        return self._proto('sphere').copyTo(self.render)

    def box(self, name, pos, scale, color, parent=None):
        node = self.new_box()
        node.reparentTo(parent or self.world_root); node.setName(name)
        node.setPos(*pos); node.setScale(*scale); node.setColor(*color)
        node.setTag('solid', '1')
        return node

    def build_map(self):
        self.box('sand-ground', (0, 0, -.7), (84, 84, 1.2), (.57, .47, .31, 1))
        wall = (.55, .42, .27, 1); crate = (.31, .22, .13, 1)
        self.obstacles = []
        def obstacle(x, y, w, d, h=4.5, color=wall):
            n = self.box('wall', (x, y, h/2-.2), (w, d, h), color)
            self.obstacles.append((x, y, w, d, h)); return n
        B = 40
        obstacle(0, -B, 82, 2, 7); obstacle(0, B, 82, 2, 7)
        obstacle(-B, 0, 2, 82, 7); obstacle(B, 0, 2, 82, 7)
        for item in [(-14,-8,16,2,4.5),(14,-8,16,2,4.5),(0,-20,2,12,4.5),
                     (-26,-22,10,2,4.5),(26,-22,10,2,4.5),(-24,8,2,14,4.5),
                     (24,8,2,14,4.5),(0,6,10,2,3.5),(-10,22,8,2,4),(10,22,8,2,4),(0,-30,14,2,5)]:
            obstacle(*item)
        rng = random.Random(7)
        for _ in range(26):
            x, y = (rng.random()-.5)*72, (rng.random()-.5)*64-4
            if math.hypot(x, y-34) < 7: continue
            size = rng.choice([1.6, 2.2, 2.8])
            obstacle(x, y, size, size, size, crate)
        # decorative barrels
        for i in range(14):
            x, y = (rng.random()-.5)*70, (rng.random()-.5)*60-4
            b = self.new_box(); b.reparentTo(self.world_root)
            b.setPos(x, y, .55); b.setScale(.45, .45, .55); b.setColor(.43, .19, .10, 1)

    def build_palace_gate(self):
        self.gate_parts = []
        for x in (-5.5, 5.5): self.gate_parts.append(self.box('gate-pillar', (x, -37, 3.5), (1.3, 1.5, 7), (.45,.29,.15,1)))
        self.gate_parts.append(self.box('gate-top', (0, -37, 6.5), (12, 1.5, 1.1), (.55,.32,.12,1)))
        self.crown = self.new_sphere(); self.crown.reparentTo(self.world_root)
        self.crown.setPos(0, -38, 1.5); self.crown.setScale(.42); self.crown.setColor(1, .72, .12, 1); self.crown.hide()

    def build_vehicle_props(self):
        self.vehicle = self.box('jeep-body', (10, 28, .9), (2.1, 3.4, .9), (.18,.2,.19,1))
        self.vehicle_roof = self.box('jeep-roof', (10, 28, 1.65), (2, 2.1, .35), (.24,.25,.22,1))
        self.vehicle_active = False

    def make_soldier(self, team, is_player=False):
        root = self.render.attachNewNode('soldier')
        color = (.20,.39,.66,1) if team == 1 else (.62,.18,.13,1)
        if is_player: color = (.31,.43,.22,1)
        torso = self.new_box(); torso.reparentTo(root); torso.setPos(0,0,1.15); torso.setScale(.48,.30,.62); torso.setColor(*color)
        vest = self.new_box(); vest.reparentTo(root); vest.setPos(0,-.02,1.2); vest.setScale(.51,.32,.32); vest.setColor(.19,.21,.17,1)
        head = self.new_sphere(); head.reparentTo(root); head.setPos(0,0,1.82); head.setScale(.23); head.setColor(.67,.48,.34,1)
        helmet = self.new_sphere(); helmet.reparentTo(root); helmet.setPos(0,0,1.96); helmet.setScale(.25,.25,.14); helmet.setColor(.16,.19,.15,1)
        for x in (-.16,.16):
            leg = self.new_box(); leg.reparentTo(root); leg.setPos(x,0,.48); leg.setScale(.14,.16,.48); leg.setColor(.15,.17,.15,1)
        gun = self.new_box(); gun.reparentTo(root); gun.setPos(.31,-.34,1.25); gun.setScale(.09,.48,.09); gun.setColor(.07,.08,.08,1)
        return root

    def build_ui(self):
        self.hud = FaText(text='', pos=(.06,-.10), scale=.047, fg=(1,.91,.68,1), align=TextNode.ALeft, mayChange=True, parent=self.a2dTopLeft)
        self.hud_right = FaText(text='', pos=(-.06,-.10), scale=.047, fg=(1,.91,.68,1), align=TextNode.ARight, mayChange=True, parent=self.a2dTopRight)
        self.center_msg = FaText(text='', pos=(0,.15), scale=.075, fg=(1,.72,.2,1), align=TextNode.ACenter, mayChange=True, parent=self.aspect2d)
        self.menu_frame = DirectFrame(frameColor=(.025,.035,.045,.94), frameSize=(-1.05,1.05,-.8,.8), pos=(0,0,0), parent=self.aspect2d)
        self.menu_title = FaText(text='کپسول استرایک\nCAPSULE STRIKE', pos=(0,.52), scale=.09, fg=(.95,.68,.22,1), align=TextNode.ACenter, parent=self.menu_frame)
        self.menu_info = FaText(text='', pos=(0,.12), scale=.047, fg=(.9,.88,.8,1), align=TextNode.ACenter, mayChange=True, parent=self.menu_frame)
        self.menu_hint = FaText(text='', pos=(0,-.54), scale=.042, fg=(.95,.72,.28,1), align=TextNode.ACenter, mayChange=True, parent=self.menu_frame)
        self.menu_buttons = []
        self.panel_frame = DirectFrame(frameColor=(.025,.035,.045,.96), frameSize=(-1.0,1.0,-.76,.76), pos=(0,0,0), parent=self.aspect2d)
        self.panel_frame.hide()
        self.panel_text = FaText(text='', pos=(0,.56), scale=.05, fg=(.95,.91,.8,1), align=TextNode.ACenter, mayChange=True, parent=self.panel_frame)
        self.panel_hint = FaText(text='' if TOUCH else 'ESC بستن پنل', pos=(0,-.62), scale=.04, fg=(1,.72,.25,1), parent=self.panel_frame)
        if TOUCH:
            self.build_touch_ui()

    # ------------------------------------------------------------------ touch UI
    def mk_button(self, text, pos, command, parent, scale=.07, w=1.0, ts=.8, args=()):
        kw = {}
        if FaText.FONT is not None:
            kw['text_font'] = FaText.FONT
        return DirectButton(text=fa(text), text_fg=(1,1,1,1), text_scale=ts, text_pos=(0,-.25*ts),
                            scale=scale, pos=(pos[0], 0, pos[1]), parent=parent,
                            frameColor=(.08,.10,.12,.62), frameSize=(-w,w,-1,1), relief=DGG.FLAT,
                            command=command, extraArgs=list(args), pressEffect=0, **kw)

    def build_touch_ui(self):
        BL, BR, BC = self.a2dBottomLeft, self.a2dBottomRight, self.a2dBottomCenter
        self.move_btns = {}
        for key, label, pos in (('w', '^', (.34,.56)), ('a', '<', (.14,.36)), ('d', '>', (.54,.36)), ('s', 'v', (.34,.16))):
            self.move_btns[key] = self.mk_button(label, pos, self.touch_move, BL, scale=.085, args=[key])
        self.mk_button('STOP', (.34,.36), self.touch_stop, BL, scale=.085, ts=.5)
        fire = self.mk_button('FIRE', (-.22,.30), None, BR, scale=.12, ts=.6)
        fire.bind(DGG.B1PRESS, lambda e: self.begin_fire())
        fire.bind(DGG.B1RELEASE, lambda e: self.end_fire())
        fire.bind(DGG.WITHOUT, lambda e: self.end_fire())
        self.mk_button('R', (-.47,.14), self.reload, BR, scale=.085)
        self.mk_button('ZOOM', (-.47,.42), self.toggle_zoom, BR, scale=.085, ts=.5)
        self.run_btn = self.mk_button('RUN', (-.35,.12), self.touch_toggle_run, BC, scale=.07, ts=.5)
        self.crouch_btn = self.mk_button('CRCH', (-.17,.12), self.toggle_crouch_touch, BC, scale=.07, ts=.45)
        self.mk_button('JUMP', (.01,.12), self.jump, BC, scale=.07, ts=.45)
        self.mk_button('WPN', (.19,.12), self.cycle_weapon, BC, scale=.07, ts=.5)
        self.mk_button('CAR', (.37,.12), self.use_vehicle, BC, scale=.07, ts=.5)
        self.mk_button('SHOP', (.55,.12), self.open_shop, BC, scale=.07, ts=.5)
        self.mk_button('MENU', (0,-.10), self.touch_menu, self.a2dTopCenter, scale=.06, w=1.4, ts=.55)
        # main-menu buttons
        self.menu_btns = [
            self.mk_button('تیم', (-.55,-.42), self.change_team, self.menu_frame, scale=.07, w=3.0),
            self.mk_button('سختی', (0,-.42), self.cycle_difficulty, self.menu_frame, scale=.07, w=3.0),
            self.mk_button('شروع بازی', (.55,-.42), self.start_game, self.menu_frame, scale=.07, w=3.6),
        ]
        # panel buttons: number row, close, graphics, hub
        self.panel_nums = [self.mk_button(str(i+1), (-.84+.24*i,-.40), self.panel_choice, self.panel_frame,
                                          scale=.06, args=[i+1]) for i in range(8)]
        self.panel_close = self.mk_button('بستن', (0,-.62), self.close_panel, self.panel_frame, scale=.06, w=2.4)
        self.gfx_btns = [self.mk_button('-', (-.2,-.40), self.change_graphics, self.panel_frame, scale=.06, args=[-1]),
                         self.mk_button('+', (.2,-.40), self.change_graphics, self.panel_frame, scale=.06, args=[1])]
        hub = [('مأموریت‌ها','missions'), ('تنظیمات','settings'), ('زرادخانه','armory'),
               ('موجودی','inventory'), ('رتبه','rank')]
        self.hub_btns = [self.mk_button(label, (-.5 if i % 2 == 0 else .5, .25-.22*(i//2)), self.open_panel,
                                        self.panel_frame, scale=.06, w=3.2, args=[name])
                         for i, (label, name) in enumerate(hub)]
        self.hub_btns.append(self.mk_button('خروج به منوی اصلی', (0,-.2), self.touch_to_main_menu, self.panel_frame, scale=.06, w=4.6))
        self.restart_btn = self.mk_button('شروع دوباره', (0,-.25), self.restart_game, self.aspect2d, scale=.08, w=3.6)
        self.restart_btn.hide()
        self.show_panel_buttons(None)

    def show_panel_buttons(self, name):
        if not TOUCH:
            return
        counts = {'missions': len(MISSIONS), 'armory': len(WEAPONS), 'inventory': 2, 'shop': 8}
        for i, b in enumerate(self.panel_nums):
            (b.show if i < counts.get(name, 0) else b.hide)()
        for b in self.gfx_btns:
            (b.show if name == 'settings' else b.hide)()
        for b in self.hub_btns:
            (b.show if name == 'hub' else b.hide)()

    def mark_button(self, btn, on):
        btn['frameColor'] = (.75,.45,.10,.8) if on else (.08,.10,.12,.62)

    def refresh_move_buttons(self):
        for key, b in self.move_btns.items():
            self.mark_button(b, key in self.keys)

    def touch_move(self, key):
        opp = {'w': 's', 's': 'w', 'a': 'd', 'd': 'a'}[key]
        if key in self.keys:
            self.keys.discard(key)
        else:
            self.keys.discard(opp); self.keys.add(key)
        self.refresh_move_buttons()

    def touch_stop(self):
        self.keys.clear(); self.refresh_move_buttons()

    def touch_toggle_run(self):
        self.sprinting = not self.sprinting; self.mark_button(self.run_btn, self.sprinting)

    def toggle_crouch_touch(self):
        self.toggle_crouch(); self.mark_button(self.crouch_btn, self.crouching)

    def cycle_weapon(self):
        owned = [w for w in WEAPONS if w in self.owned]
        if owned:
            self.select_weapon(owned[(owned.index(self.current_weapon) + 1) % len(owned)] if self.current_weapon in owned else owned[0])

    def cycle_difficulty(self):
        self.set_difficulty((self.difficulty_index + 1) % len(DIFFICULTIES))

    def touch_menu(self):
        if not self.started or self.over:
            return
        if self.paused_panel:
            self.close_panel()
        else:
            self.open_panel('hub')

    def touch_to_main_menu(self):
        self.close_panel(); self.escape_action()

    # one-finger look / tap-to-fire (Panda3D on Android reports a single touch)
    def touch_down(self):
        if not (self.started and not self.over and not self.paused_panel):
            return
        if not self.mouseWatcherNode.hasMouse():
            return
        m = self.mouseWatcherNode.getMouse()
        self.t_down = True; self.t_moved = False; self.t_fire = False
        self.t_hold = 0.0; self.t_path = 0.0; self.t_last = (m.x, m.y)

    def touch_up(self):
        if self.t_down and not self.t_moved and not self.t_fire and self.started and not self.over and not self.paused_panel:
            self.shoot()
        self.t_down = False
        if self.t_fire:
            self.end_fire()
        self.t_fire = False

    def update_touch(self, dt):
        if not self.t_down or not self.mouseWatcherNode.hasMouse():
            return
        m = self.mouseWatcherNode.getMouse()
        dx = m.x - self.t_last[0]; dy = m.y - self.t_last[1]
        self.t_last = (m.x, m.y)
        self.t_path += abs(dx) + abs(dy)
        if self.t_path > .06:
            self.t_moved = True
        if self.t_moved or self.t_fire:
            self.yaw -= dx * 95
            self.pitch = max(-75, min(75, self.pitch + dy * 60))
        elif self.t_hold >= 0:
            self.t_hold += dt
            if self.t_hold > .3:      # long press without moving = hold fire
                self.t_fire = True
                self.begin_fire()

    def show_menu(self):
        self.started = False; self.menu_frame.show(); self.panel_frame.hide()
        self.menu_info.setText(
            f'نبرد ۲۰ در برابر ۲۰ در میدان «کاروانسرا»\n'
            f'تیمت را در سه دست پیروز کن؛ اگر گارد جاویدان برنده شود، دروازه کاخ باز می‌شود و باید تاج را برداری.\n\n'
            f'تیم: {"گارد جاویدان" if self.my_team==1 else "ارتش جمهوری"}   |   سختی: {DIFFICULTIES[self.difficulty_index]["name"]}\n'
            f'مأموریت: {MISSIONS[self.mission_index][0]}\n\n'
            + ('' if TOUCH else 'انتخاب تیم:  T   |   سختی: F1 تا F4   |   شروع: ENTER'))
        self.menu_hint.setText('کشیدن انگشت = نگاه · لمس = شلیک · نگه‌داشتن = رگبار · دکمه‌ها = حرکت' if TOUCH else
                               'WASD حرکت · موس نگاه · کلیک چپ شلیک · کلیک راست نشانه · R خشاب · E سوار خودرو')
        self.accept('enter', self.start_game)
        self.accept('t', self.change_team)
        for i in range(4): self.accept(f'f{i+1}', self.set_difficulty, [i])
        self.set_mouse_capture(False)

    def start_game(self):
        if self.started: return
        self.ignore('enter'); self.ignore('t')
        for i in range(4): self.ignore(f'f{i+1}')
        self.accept('f1', self.open_panel, ['missions'])
        self.accept('f2', self.open_panel, ['settings'])
        self.accept('f3', self.open_panel, ['armory'])
        self.accept('f4', self.open_panel, ['inventory'])
        self.accept('f5', self.open_panel, ['rank'])
        self.started = True; self.over = False; self.menu_frame.hide(); self.center_msg.setText('')
        if TOUCH:
            self.touch_stop()
        self.diff = DIFFICULTIES[self.difficulty_index]
        self.player = Soldier(self, 'تو', self.my_team, (0, 34, 0), True)
        self.player.hp = 100; self.player.max_hp = 100
        self.allies = [Soldier(self, f'یار-{i+1}', self.my_team, self.spawn_pos(self.my_team), False) for i in range(19)]
        self.enemies = [Soldier(self, f'دشمن-{i+1}', self.enemy_team, self.spawn_pos(self.enemy_team), False) for i in range(20)]
        self.soldiers = self.allies + self.enemies
        self.camera.setPos(0, 34, 1.7); self.yaw = 0; self.pitch = 0
        self.set_mouse_capture(True)
        self.update_hud()
        self.center_msg.setText('مأموریت آغاز شد!')
        self.center_msg_timer = 2.2

    def spawn_pos(self, team):
        for _ in range(200):
            x = random.uniform(-34,34); y = random.uniform(5,29) if team == 2 else random.uniform(17,35)
            if not self.blocked(x,y,.8): return (x,y,0)
        return (random.uniform(-30,30), 20 if team==1 else 0, 0)

    def set_mouse_capture(self, enabled):
        if TOUCH:
            self.mouse_captured = False
            return
        self.mouse_captured = enabled
        props = WindowProperties(); props.setCursorHidden(enabled)
        self.win.requestProperties(props)
        if enabled:
            self.win.movePointer(0, self.win.getXSize()//2, self.win.getYSize()//2)

    def change_team(self):
        self.my_team = 2 if self.my_team == 1 else 1; self.enemy_team = 3-self.my_team; self.show_menu()

    def set_difficulty(self, index):
        self.difficulty_index = index; self.show_menu()

    def key_down(self, key): self.keys.add(key)
    def key_up(self, key): self.keys.discard(key)
    def set_sprint(self, value): self.sprinting = value
    def toggle_crouch(self): self.crouching = not self.crouching
    def jump(self):
        if self.started and not self.over and not self.paused_panel: self.player.node.setZ(min(1.0, self.player.node.getZ()+.18))
    def toggle_aim(self): self.aiming = not self.aiming
    def toggle_zoom(self):
        self.camera.node().getLens().setFov(42 if self.camera.node().getLens().getFov()[0] > 50 else 75)
    def toggle_fire_mode(self):
        cfg = WEAPONS[self.current_weapon]; cfg['auto'] = not cfg['auto']
        self.center_msg.setText('حالت رگبار' if cfg['auto'] else 'حالت تک‌تیر'); self.center_msg_timer=1.2

    def select_weapon(self, name):
        if name not in self.owned: return
        self.current_weapon = name; self.update_hud()

    def begin_fire(self):
        self.fire_held = True
        if self.started and not self.over and not self.paused_panel: self.shoot()
    def end_fire(self): self.fire_held = False

    def shoot(self):
        if not self.started or self.over or self.paused_panel or self.reload_timer > 0: return
        state = self.weapon_state[self.current_weapon]; cfg = WEAPONS[self.current_weapon]
        if state['ammo'] <= 0:
            self.center_msg.setText('خشاب خالی است — R برای تعویض'); self.center_msg_timer=1.5; return
        if self.fire_timer > 0: return
        state['ammo'] -= 1; self.fire_timer = cfg['rate']
        origin = self.camera.getPos(self.render); direction = self.camera.getQuat(self.render).getForward()
        candidates=[]
        for bot in self.enemies + self.allies:
            if not bot.alive: continue
            target = bot.node.getPos(self.render) + Vec3(0,0,1.2)
            delta = target-origin; dist = delta.length()
            if dist < .01 or dist > (105 if self.current_weapon=='AWM' else 65): continue
            dot = direction.dot(delta.normalized())
            if dot > .992 - cfg['spread']:
                candidates.append((dist, bot))
        if candidates:
            target = min(candidates, key=lambda x:x[0])[1]
            damage = cfg['damage']
            if self.current_weapon == 'Shotgun': damage *= 1.0
            target.hp -= damage
            if target.hp <= 0: self.kill_bot(target, by_player=True, killer_team=self.my_team)
        self.update_hud()

    def reload(self):
        if not self.started or self.over or self.reload_timer > 0: return
        cfg = WEAPONS[self.current_weapon]; state = self.weapon_state[self.current_weapon]
        if state['ammo'] >= cfg['mag'] or state['reserve'] <= 0: return
        self.reload_timer = 1.6 if self.current_weapon != 'AWM' else 2.4
        self.center_msg.setText('در حال تعویض خشاب...'); self.center_msg_timer=1.5

    def kill_bot(self, bot, by_player=False, killer_team=None):
        if not bot.alive: return
        bot.alive = False; bot.node.hide(); bot.respawn = 9999.0
        if killer_team is not None: self.team_scores[killer_team] += 1
        if by_player:
            self.player.kills += 1; self.credits += 300; self.xp += 35
            self.ledger.append({'reason':'کشتن دشمن','amount':300})
        self.update_hud()

    def damage_player(self, amount):
        if not self.player or not self.player.alive: return
        if self.armor > 0:
            absorbed = min(self.armor, amount*.5); self.armor -= absorbed; amount -= absorbed
        self.player.hp -= amount
        if self.player.hp <= 0:
            self.player.hp = 0; self.player.alive = False; self.player.respawn = 999
            self.player_deaths += 1
            self.center_msg.setText('کشته شدی! تا پایان دست تماشا کن.'); self.center_msg_timer=3
        self.update_hud()

    def bot_ai(self, bot, dt):
        if not bot.alive:
            bot.respawn -= dt
            if bot.respawn <= 0:
                bot.alive=True; bot.hp=bot.max_hp if bot.team==1 else self.diff['hp']
                bot.node.setPos(*self.spawn_pos(bot.team)); bot.node.show(); bot.cooldown=random.uniform(.4,1.2)
            return
        foes = self.enemies if bot.team == self.my_team else self.allies + ([self.player] if self.player and self.player.alive else [])
        valid = [f for f in foes if f and f.alive]
        if not valid: return
        pos = bot.node.getPos(self.render)
        target = min(valid, key=lambda f:(f.node.getPos(self.render)-pos).lengthSquared())
        tpos = target.node.getPos(self.render); delta=tpos-pos; dist=max(.001,delta.length())
        bot.cooldown -= dt
        if dist > 10:
            direction=delta; direction.normalize(); bot.node.setPos(pos + direction*self.diff['speed']*dt)
            bot.node.lookAt(tpos.x, tpos.y, pos.z+1.3)
        elif bot.cooldown <= 0:
            bot.cooldown = self.diff['cooldown'] * random.uniform(.75,1.3)
            if random.random() < self.diff['accuracy']:
                if target is self.player: self.damage_player(self.diff['damage']*random.uniform(.75,1.25))
                else:
                    target.hp -= self.diff['damage']
                    if target.hp <= 0: self.kill_bot(target, killer_team=bot.team)

    def blocked(self, x, y, radius=.5):
        for ox,oy,w,d,h in self.obstacles:
            if abs(x-ox) < w/2+radius and abs(y-oy) < d/2+radius: return True
        return False

    def move_player(self, dt):
        if not self.player or not self.player.alive: return
        speed = 8.0 if self.sprinting else 5.0
        if self.crouching: speed *= .55
        if self.vehicle_active: speed *= 1.7
        forward = (('w' in self.keys) - ('s' in self.keys))
        side = (('d' in self.keys) - ('a' in self.keys))
        angle=math.radians(self.yaw)
        dx = (math.sin(angle)*forward + math.cos(angle)*side)*speed*dt
        dy = (math.cos(angle)*forward - math.sin(angle)*side)*speed*dt
        pos=self.camera.getPos(self.render); nx=max(-37,min(37,pos.x+dx)); ny=max(-37,min(37,pos.y+dy))
        if not self.blocked(nx,ny,.45): self.camera.setPos(nx,ny,pos.z)
        self.player.node.setPos(nx,ny,0)

    def use_vehicle(self):
        if not self.started or self.over: return
        p=self.camera.getPos(self.render); v=self.vehicle.getPos(self.render)
        if (p-v).length() < 5:
            self.vehicle_active = not self.vehicle_active
            self.center_msg.setText('سوار خودرو شدی' if self.vehicle_active else 'از خودرو پیاده شدی'); self.center_msg_timer=1.5

    def open_shop(self):
        if not self.started or self.over: return
        self.open_panel('shop')

    def open_panel(self, name):
        if not self.started or self.over: return
        self.paused_panel = name; self.panel_frame.show(); self.set_mouse_capture(False)
        lines=[]
        if name == 'missions':
            lines=['انتخاب مأموریت']
            for i,(title,desc,rank,reward) in enumerate(MISSIONS):
                lock = self.rank_index() < rank and i not in self.completed
                lines.append(f'{i+1}. {title} | رتبه {rank} | پاداش {reward} | '+('قفل' if lock else 'آزاد'))
            lines.append('عدد ۱ تا ۷ برای انتخاب مأموریت')
        elif name == 'settings':
            lines=['تنظیمات',f'گرافیک: {self.settings["graphics"]}',f'حساسیت موس: {self.settings["camera"]}',
                   'کلیدهای F6/F7 برای تغییر گرافیک']
        elif name == 'armory':
            lines=['زرادخانه']
            for i,n in enumerate(WEAPONS): lines.append(f'{i+1}. {n} '+('✓' if n in self.owned else f'قیمت {WEAPON_PRICES.get(n,0)}'))
            lines.append('برای خرید، شماره سلاح را بزن')
        elif name == 'inventory':
            lines=['موجودی',f'Credits: {self.credits} | XP: {self.xp}',f'Medkit: {self.medkits} | Grenade: {self.grenades}',
                   f'Armor: {self.armor}', '۱ استفاده از Medkit (۱۰۰ اعتبار) | ۲ بستن']
        elif name == 'rank':
            lines=['درجه نظامی',f'رتبه فعلی: {self.rank_name()}',f'XP: {self.xp} | Credits: {self.credits}']
            lines += [f'{i+1}. {r} — {xp} XP' for i,(r,xp) in enumerate(RANKS)]
        elif name == 'shop':
            lines=['بازار نظامی',f'موجودی: {self.credits} Credits','۱ Medkit (۱۰۰)','۲ Grenade (۱۵۰)','۳ Ammo (۲۰۰)','۴ Armor Upgrade (۶۵۰)','۵ تعمیر خودرو (۳۰۰)','۶ Fuel (۱۸۰)','۷ Accuracy Upgrade (۷۰۰)','۸ Magazine Upgrade (۵۵۰)','ESC بستن']
        if name == 'hub':
            lines = ['منو']
        self.panel_text.setText('\n'.join(lines))
        self.show_panel_buttons(name)
        self.accept('escape', self.close_panel)
        if name in ('missions','armory','inventory','shop'):
            for i in range(1,9): self.accept(str(i), self.panel_choice, [i])
        if name=='settings':
            self.accept('f6', self.change_graphics, [-1]); self.accept('f7', self.change_graphics, [1])

    def panel_choice(self, number):
        name=self.paused_panel
        if name=='missions' and 1<=number<=len(MISSIONS):
            i=number-1; _,_,rank,_=MISSIONS[i]
            if self.rank_index()>=rank or i in self.completed:
                self.mission_index=i; self.close_panel(); self.center_msg.setText('مأموریت انتخاب شد'); self.center_msg_timer=1.5
        elif name=='armory' and 1<=number<=len(WEAPONS):
            weapon=list(WEAPONS)[number-1]
            if weapon in self.owned: self.select_weapon(weapon); self.close_panel()
            else:
                price=WEAPON_PRICES.get(weapon,0)
                if self.credits>=price:
                    self.credits-=price; self.owned.append(weapon); self.weapon_state[weapon]={'ammo':WEAPONS[weapon]['mag'],'reserve':WEAPONS[weapon]['reserve']}; self.close_panel(); self.save_game()
        elif name=='inventory':
            if number==1 and self.medkits>0 and self.credits>=100:
                self.medkits-=1; self.credits-=100; self.player.hp=min(100,self.player.hp+50); self.close_panel(); self.update_hud()
            elif number==2: self.close_panel()
        elif name=='shop': self.buy_shop_item(number)

    def buy_shop_item(self, n):
        items={1:('Medkit',100),2:('Grenade',150),3:('Ammo',200),4:('Armor Upgrade',650),5:('Vehicle Repair',300),6:('Fuel',180),7:('Accuracy Upgrade',700),8:('Magazine Upgrade',550)}
        if n not in items: return
        item,price=items[n]
        if self.credits<price: self.center_msg.setText('اعتبار کافی نیست'); self.center_msg_timer=1.2; return
        self.credits-=price
        if item=='Medkit': self.medkits+=1
        elif item=='Grenade': self.grenades+=1
        elif item=='Ammo':
            for state in self.weapon_state.values(): state['reserve']+=90
        elif item=='Armor Upgrade': self.upgrades['armor']+=1; self.armor+=25
        elif item=='Accuracy Upgrade': self.upgrades['accuracy']+=1
        elif item=='Magazine Upgrade': self.upgrades['mag']+=1
        self.ledger.append({'reason':'خرید '+item,'amount':-price}); self.save_game(); self.open_panel('shop')

    def change_graphics(self, direction):
        options=['Low','Medium','High','Ultra']; idx=options.index(self.settings['graphics'])
        self.settings['graphics']=options[max(0,min(3,idx+direction))]; self.panel_text.setText('تنظیمات\nگرافیک: '+self.settings['graphics']+'\nبا F6/F7 تغییر بده'); self.save_game()

    def close_panel(self):
        self.panel_frame.hide(); self.paused_panel=None
        self.t_down = False
        for i in range(1,9): self.ignore(str(i))
        self.ignore('f6'); self.ignore('f7'); self.ignore('escape')
        self.set_mouse_capture(True)

    def rank_index(self):
        idx=0
        for i,(_,xp) in enumerate(RANKS):
            if self.xp>=xp: idx=i
        return idx
    def rank_name(self): return RANKS[self.rank_index()][0]

    def escape_action(self):
        if self.paused_panel: self.close_panel()
        elif self.started and not self.over:
            self.started=False; self.show_menu()

    def finish_game(self, win, message):
        self.over=True; self.set_mouse_capture(False)
        self.center_msg.setText(('پیروزی!' if win else 'شکست!')+'\n'+message+'\n' + ('برای شروع دوباره دکمه را بزن' if TOUCH else 'برای شروع دوباره ENTER را بزن'))
        if TOUCH:
            self.restart_btn.show()
        self.center_msg_timer=999
        self.accept('enter', self.restart_game)
        mission=MISSIONS[self.mission_index]
        self.xp += 350 if win else 100
        if win:
            if self.mission_index not in self.completed: self.completed.append(self.mission_index)
            reward=mission[3]; self.credits+=reward
            self.ledger.append({'reason':'تکمیل مأموریت: '+mission[0],'amount':reward})
        self.history.insert(0, {'mission':mission[0], 'win':bool(win), 'kills':self.player.kills, 'date':time.strftime('%Y-%m-%d')})
        self.history=self.history[:25]; self.save_game()

    def restart_game(self):
        self.ignore('enter')
        if TOUCH:
            self.restart_btn.hide()
        for bot in self.soldiers: bot.node.removeNode()
        self.player.node.removeNode()
        self.started=False; self.over=False; self.allies=[]; self.enemies=[]; self.soldiers=[]
        self.team_scores=[0,0,0]; self.round_number=1; self.round_time=0; self.round_end_wait=0; self.round_wins=[0,0,0]
        self.gate_open=False; self.crown.hide(); self.player_deaths=0
        self.start_game()

    def open_gate(self):
        if self.gate_open: return
        self.gate_open=True
        for part in self.gate_parts: part.hide()
        self.crown.show(); self.center_msg.setText('دروازه کاخ باز شد! به سمت تاج برو!'); self.center_msg_timer=4

    def update_hud(self):
        if not self.player: return
        cfg=WEAPONS[self.current_weapon]; st=self.weapon_state[self.current_weapon]
        self.hud.setText(f'سلامتی: {int(self.player.hp)}   زره: {int(self.armor)}\nکشته‌ها: {self.player.kills}   دست: {self.round_number}/3')
        self.hud_right.setText(f'{self.current_weapon}\n{st["ammo"]} / {st["reserve"]}\nگارد {self.team_scores[1]} : {self.team_scores[2]} جمهوری\nCredits: {self.credits}')

    def update(self, task):
        dt=min(globalClock.getDt(), .05)
        if self.started and not self.over and not self.paused_panel:
            self.move_player(dt)
            self.update_touch(dt)
            self.update_camera()
            if self.fire_timer>0: self.fire_timer-=dt
            if self.reload_timer>0:
                self.reload_timer-=dt
                if self.reload_timer<=0:
                    cfg=WEAPONS[self.current_weapon]; st=self.weapon_state[self.current_weapon]
                    take=min(cfg['mag']-st['ammo'],st['reserve']); st['ammo']+=take; st['reserve']-=take
            if self.fire_held and WEAPONS[self.current_weapon]['auto'] and self.fire_timer<=0: self.shoot()
            if self.player and self.player.alive and time.time()%1<dt and self.player.hp<100: self.player.hp=min(100,self.player.hp+.5)
            for bot in self.soldiers: self.bot_ai(bot,dt)
            self.update_round(dt)
            self.update_hud()
        if self.center_msg_timer>0:
            self.center_msg_timer-=dt
            if self.center_msg_timer<=0: self.center_msg.setText('')
        return task.cont

    def update_camera(self):
        if self.mouse_captured and self.mouseWatcherNode.hasMouse():
            md=self.win.getPointer(0); cx=self.win.getXSize()//2; cy=self.win.getYSize()//2
            dx=md.getX()-cx; dy=md.getY()-cy
            if dx or dy:
                self.yaw-=dx*self.mouse_sensitivity; self.pitch=max(-75,min(75,self.pitch+dy*self.mouse_sensitivity))
                self.win.movePointer(0,cx,cy)
        self.camera.setHpr(self.yaw,self.pitch,0)
        if self.player:
            z=1.25 if self.crouching else 1.7
            self.camera.setZ(z)

    def update_round(self, dt):
        if self.gate_open:
            if self.my_team==1 and self.player.alive:
                p=self.camera.getPos(self.render)
                if math.hypot(p.x,p.y+38)<2.2: self.finish_game(True,'تاج پادشاهی را برداشتی و گارد جاویدان پیروز شد!')
            elif self.my_team==1 and not self.player.alive: self.finish_game(False,'پیش از رسیدن به تاج از پا درآمدی.')
            return
        self.round_time+=dt
        alive_allies=sum(1 for b in self.allies if b.alive)+(1 if self.player.alive else 0)
        alive_enemies=sum(1 for b in self.enemies if b.alive)
        if self.round_end_wait>0:
            self.round_end_wait-=dt
            if self.round_end_wait<=0: self.new_round()
            return
        if alive_enemies==0 or alive_allies==0 or self.round_time>=130:
            winner=self.my_team if alive_allies>alive_enemies else self.enemy_team
            self.round_wins[winner]+=1
            self.credits += 1500 if winner==self.my_team else 800
            if winner==1:
                self.open_gate()
                if self.my_team!=1: self.finish_game(False,'گارد جاویدان دست را برد، دروازه را گشود و تاج را گرفت.')
                return
            if self.round_wins[self.enemy_team]>=3:
                self.finish_game(self.my_team==2,'ارتش جمهوری سه دست را برد.')
                return
            self.center_msg.setText(f'دست {self.round_number} تمام شد — {"تیم تو برد" if winner==self.my_team else "دشمن برد"}')
            self.center_msg_timer=4; self.round_end_wait=4

    def new_round(self):
        self.round_number+=1; self.round_time=0; self.player.hp=100; self.player.alive=True
        self.player.node.show(); self.camera.setPos(0,34,1.7); self.yaw=0; self.pitch=0
        for bot in self.soldiers:
            bot.alive=True; bot.hp=100 if bot.team==1 else self.diff['hp']; bot.node.show(); bot.node.setPos(*self.spawn_pos(bot.team)); bot.cooldown=random.uniform(.3,1.4)
        for name,cfg in WEAPONS.items():
            st=self.weapon_state[name]; st['ammo']=cfg['mag']; st['reserve']=max(st['reserve'],cfg['reserve']//2)
        self.center_msg.setText(f'دست {self.round_number} شروع شد'); self.center_msg_timer=2


# Panda3D clock is exposed globally by ShowBase.
from direct.showbase.ShowBaseGlobal import globalClock
