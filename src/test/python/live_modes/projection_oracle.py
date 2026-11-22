"""Getter-based projection fixtures, not extraction of hidden native/save state.

Only the documented portable LPST input is constructed. Native C++ and the
qualified packaged C++/WASM validate/decode it and evaluate the actual profiles.
No projection arithmetic is implemented here.
"""
from pathlib import Path
import hashlib, json, math, shutil, struct, subprocess

REGIONS = ('arms', 'shoulders', 'chest', 'core', 'back', 'legs')
f32 = lambda n: struct.unpack('<f', struct.pack('<f', n))[0]

def settings_and_profiles(root: Path, mode=1):
    settings = json.loads((root/'inputs/signed-settings.json').read_bytes())
    settings['nutrition']['mode'] = ('off', 'standalone', 'survival')[mode]
    return {'settings': settings, 'profiles': [json.loads(p.read_bytes())
        for p in sorted((root/'inputs/signed-profiles').glob('*.json'))]}

def native_requests(root: Path, requests):
    admission = json.loads((root/'artifact-admission.json').read_bytes())
    cli = Path(admission['lpCli']['path'])
    if hashlib.sha256(cli.read_bytes()).hexdigest() != admission['lpCli']['sha256']:
        raise ValueError('Actual LP CLI pin changed')
    result = subprocess.run([str(cli)], input=''.join(json.dumps(r)+'\n' for r in requests),
        text=True, capture_output=True, timeout=5, check=True)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    if len(rows) != len(requests) or not all(r.get('ok') is True for r in rows):
        raise ValueError('Actual native CLI rejected projection fixture: '+result.stdout)
    return rows

def projection_fixture(root: Path, conditions, reserve, day, config):
    if len(conditions) != 6 or any(type(x) not in (int,float) or not math.isfinite(x)
            or not -1 <= x <= 1 or x != f32(x) for x in [*conditions, reserve]):
        raise ValueError('Six actual finite float32 conditions and reserve required')
    if not math.isfinite(day) or day < 0 or day != f32(day):
        raise ValueError('Actual finite float32 calendar getter required')
    initial = native_requests(root, [{'schema':1, 'op':'initial', 'profile':'himbo', 'day':day, 'config':config}])[0]
    return projection_state(initial['state'], conditions, reserve)


def projection_state(initial, conditions, reserve):
    """Insert recorded conditions/reserve into the native initial-state bytes."""
    if len(conditions) != len(REGIONS) or any(type(value) not in (int, float) or not -1 <= value <= 1
                                              for value in (*conditions, reserve)):
        raise ValueError('Projection conditions and reserve must be finite and bounded')
    data = bytearray(initial)
    if len(data) != 192 or data[:4] != b'LPST' or struct.unpack_from('<II', data, 4) != (2,176):
        raise ValueError('Native portable codec contract differs')
    # Actual Core.cpp: conditions at28+24*i, reserve172; retain valid initial
    # clocks/quota fields. These inputs do not recover hidden elapsed time.
    for index, condition in enumerate(conditions):
        struct.pack_into('<d', data, 28+24*index, condition)
    struct.pack_into('<d', data, 172, reserve)
    checksum = 2166136261
    for value in data[:188]:
        checksum = ((checksum ^ value)*16777619) & 0xffffffff
    struct.pack_into('<I', data, 188, checksum)
    return list(data)

def evaluate(root: Path, conditions, reserve, day, mode=1, compare_wasm=True):
    config = settings_and_profiles(root, mode)
    state = projection_fixture(root, conditions, reserve, day, config)
    request = {'schema':1, 'op':'evaluate', 'profile':'himbo', 'state':state, 'config':config}
    native = native_requests(root, [request])[0]
    if [native['regions'][name]['condition'] for name in REGIONS] != list(conditions) or native['nutrition']['reserve'] != reserve:
        raise ValueError('Native decoder does not reproduce observed getter projection inputs')
    result = {'scope':'reconstructed float32 getter projection fixture; no full hidden-state claim',
        'request':request, 'native':native, 'gameAbsoluteTolerance':1e-5,
        'sourceRetentionTolerance':1e-7, 'internalConditionBitExactClaim':False}
    if compare_wasm:
        admission = json.loads((root/'artifact-admission.json').read_bytes())
        plugin = Path(admission['wasmPlugin'])
        if hashlib.sha256((plugin/'kernel.js').read_bytes()).hexdigest() != admission['wasmKernelSha256']:
            raise ValueError('Packaged WASM kernel pin changed')
        node = shutil.which('node')
        if not node: raise ValueError('Qualified Node transport unavailable')
        process = subprocess.run([node, str(Path(__file__).with_name('wasm_oracle.cjs')), str(plugin)],
            input=json.dumps(request)+'\n', text=True, capture_output=True, timeout=5, check=True)
        wasm = json.loads(process.stdout)
        if not wasm.get('ok') or set(wasm['morphs']) != set(native['morphs']) or any(
                abs(wasm['morphs'][name]-value)>2e-12 for name,value in native['morphs'].items()):
            raise ValueError('Actual packaged WASM/native projection mismatch')
        result['wasm'] = wasm
    # Same actual evaluator/profile with only response changed is the negative
    # control; it prevents a zero/end-point or linear path passing as S coverage.
    linear_config = json.loads(json.dumps(config))
    for profile in linear_config['profiles']:
        if profile.get('schema') == 2:
            for matrix in profile['matrices'].values(): matrix['response'] = 'linear'
    result['linearControl'] = native_requests(root, [{**request,'config':linear_config}])[0]
    return result
