"""Run one offline hero rule, inventory or AI measurement under Windows hard limits."""
import argparse
from functools import cache, lru_cache
import gzip
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time
from uuid import uuid4
from hero_audit_test_sources import archive as archive_test, equivalent as same_test
from hero_audit_provenance import GREAT_GOD_CHANGES, GOD_CHECKPOINT_METHOD_ONLY, alternate_contexts, eligible

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from wujiang.tools.ai_stress import (
    ChildGroup, RunLock, SCENARIOS, atomic_json, native_binaries, read_json, source_identity, start_child, stop_child,
    source_files,
)
from wujiang.tools.ai_stress_resources import pressure_reason, process_memory, system_resources

CASES = ROOT / 'docs' / 'hero-audit-cases.json'
REPORTS = ROOT / 'reports' / 'hero-rule-audit'
CURRENT = REPORTS / 'current'
HERO_SECONDS = 60
LIMITS = dict(cpu_percent=5, memory_mb=768)
LEGACY_COORDINATOR = 'e17d8b9b30d800436cc6d6bf468bd592c346a0028349189ae19791c3ad420fcc'
LEGACY_PROBE = 'eaa28fd0d70bf671d30e4a9709206cb72cad5828c03150d23fbf42222a3c666b'
# This exact worker revision only makes the deadline watchdog opt-in to bounded
# requests. Candidate generation, scoring, saved inputs, and recorded samples agree.
WATCHDOG_ONLY_CHANGE = ('src/wujiang/tools/ai_stress_worker.py',
                        '48cbb71fea76c708badb7e25368608f56d917296b8c2dbd67e8aa600f1dd40d6',
                        '7c84fd7ee6cc20f68377242d6551223d2fd643bbda8e9e5618bef6379c28ba8f')
# Audited on the same host before and after this Windows build change.
WINDOWS_PREVIOUS_BUILD = {'Windows-11-10.0.26300-SP0': 'Windows-11-10.0.26200-SP0'}
# In these signed inputs SynergyField.by_side contains only the
# first-tier Sword bond. Inspecting the frozen fields confirmed no stat bond.
SWORD_ONLY_TIMING_INPUTS = {
    '04b17573126cfdd6744671f03a3329032b25c427d7d70bf45e22c560354152b9',
    '900146aa1c9e2a2c2132a1affe27e54a6af7069e95f6386b0dc152bf51766f49',
    '669bc17e58c213fe1d9a7c813afb4052c549120ba406b2d1f649f941d4662ffa',
    '14ebf639c416c40dc6890e7f3468f991638a30bb12bfe6e2602dddb80bc3513a',
    '66db2ec1faa29ee031159e5eb58eed6dd296a33e28619a17410f197b54b45808',
    '0af7be4c95e2fbe39f9466b507213934a3801ea2640acc26adb403ab3b4ed123',
}
FIXED_OPPORTUNITY_ROSTERS = {
    # Signed boards saved by directed tests before roster metadata was available.
    '427f8e96e285877840207110ff9876972c8e18a0aa89b9676dfb103ae370cce1':
        {'elite_soldier', 'excel_r031', 'excel_r146'},
    '328c4e5d1d1957584e6ff88087fc6471fa3498ff9944c6caa67d92ce24d1da04':
        {'elite_soldier', 'excel_r145', 'excel_r146'},
    'f5390ddb81ddb824bb06ecae8334eb3b1d82851e49ac1577245e6e35a3ff8f0c':
        {'elite_soldier', 'excel_r031', 'excel_r145', 'excel_r146'},
    'da9402f66a55f5d67d99432f03f1346350b591ea9da6c6c576ea32c1978887cb':
        {'n', 'elite_soldier', 'excel_r146'},
    '9b9cc56ed97736439effc4911c713961293fed0f7865e17d04c828b47ce52e6d':
        {'bard', 'elite_soldier', 'excel_r158', 'excel_r162'},
    'ce87297342e04735ffb7995ff3bb7d184bf1a73ced244c289592a738ab74647a':
        {'dao_sword', 'elite_soldier', 'excel_r158', 'excel_r162'},
    'b304805716efc2ed9914f08ffaf571d51856f7e995eebe3b4d300c131dd1a6ba':
        {'bard', 'elite_soldier', 'excel_r162'},
    'cd8070958ee07f0e19e8f51aead82b98926495df1fdec10a7a8944dc427d990f':
        {'bard', 'elite_soldier', 'excel_r162'},
    '21098c0b9868fa69e766e52307d2c049f8248518fe99cd36b01f2a4d851730ee':
        {'bard', 'elite_soldier', 'excel_r162'},
    '04b17573126cfdd6744671f03a3329032b25c427d7d70bf45e22c560354152b9':
        {'bard', 'elite_soldier', 'excel_r162'},
    '351f94e249688cbe53c98478956ec7894553258f91ab0a5476328391d1f6754c':
        {'bard', 'elite_soldier', 'excel_r161'},
    '6cef18aa813c21e870d6ad058bbe0ead78b134cca9d7a934625e0e6faceedb23':
        {'bard', 'elite_soldier', 'excel_r161'},
    '0617b30d0faae2a8857c81f7f4bd89e2291f3aa6e6f56668b3e5a90b0c959847':
        {'bard', 'elite_soldier', 'excel_r161'},
    '0698943f9f5c17b26e47637225c48de4f05744a8da58ad1feeee2975c328713b':
        {'bard', 'elite_soldier', 'excel_r161'},
    '4a661fad95edbb8059dea10a07caf67c6c1793f0f48fd6b3bb724c670ea3beae':
        {'bard', 'elite_soldier', 'excel_r161'},
    '9a72d59bec88eedcd10a42f7c60b29dd8d4f91ba444d9bdac79dc32cf2382d1f':
        {'elite_soldier', 'excel_r158', 'excel_r161'},
    '1d2e084e4f29ae006c9d599fb6e4bce910dfc370f18a96c8c77267ecb84f55cb':
        {'elite_soldier', 'excel_r161'},
    '1ced2035299449999eff7860b53c95345030debd1f8a8f6f04996de7ce2a8a47':
        {'elite_soldier', 'excel_r160'},
    '421a00fd73aec4de5ff46ca9aaf1e8c4938da38042e7535e6d08762371f1a1f2':
        {'elite_soldier', 'excel_r160'},
    'af5adf4e53e96ae3bc643807a149c1e8284fa5a267ae87f7b7d55b2f86bedbbf':
        {'elite_soldier', 'excel_r160'},
    '55c4d35ba619ecfeee0cdc6b7939b396c390bfa9258bc8c7edf79cf69db2b54b':
        {'bard', 'elite_soldier', 'excel_r160'},
    '91aa058a9f84802aad8bf90c767dbd92e47b1257e62840bce1f5f5ae9b3af8c0':
        {'bard', 'elite_soldier', 'excel_r160'},
    '811b56eb3e40d1d7172c0d93b0a0f6bb968022154374b099727ae98236c3452c':
        {'bard', 'elite_soldier', 'excel_r160'},
    '2a2e10e084f6a94ce6453dabb9885974edd42552eb00a3461f93e190f14c231c':
        {'bard', 'elite_soldier', 'excel_r102', 'excel_r160'},
    'c101b35f3b4d70e44b35c29258b39360a7139e251fe04aede3195999e4a6aca6':
        {'bard', 'elite_soldier', 'excel_r160'},
    'e4677ba59b13acb6cb48e08209c6a975735e49dc5c7722a3777ea5af0ed277b1':
        {'bard', 'elite_soldier', 'excel_r047', 'excel_r055', 'excel_r160'},
    '39e3c7f599cb405dccdb324917bd48a1a711bc5475ac624fef43a3f6c0293abb':
        {'elite_soldier', 'excel_r160'},
    '568c19536cbb10548d7176269fb3175714da030fc8c3eeb502a1df0200adf47e':
        {'elite_soldier', 'excel_r158', 'excel_r159'},
    'abea672e4fe08945c1ca4c40e18776460c7e48545912b213835f1b99421b9766':
        {'elite_soldier', 'excel_r158', 'excel_r159'},
    'fe84aecaa50987a5ed78aedc6714deed186fbb27bc0f35266c56b7eb18775a6f':
        {'bard', 'elite_soldier', 'excel_r159'},
    '0ded131fc37efb5119f1c0f65771842c81e9ce1eeca669f0b8fab45c25c2e7e3':
        {'elite_soldier', 'excel_r154'},
    'feb017fb9aad72eda318484ebd61119825c36fc0b2c245c53f25e5908174d312':
        {'bard', 'elite_soldier', 'excel_r154'},
    '5bb7fd284364668fe198943976a0c5a75fb012db053378844703a7fe83c80f3b':
        {'bard', 'elite_soldier', 'excel_r102', 'excel_r154'},
    '231404b28f9a32d4b0bba45da8b4bde119e7d2cb05b0b0ff4fb69f0d93b9c99d':
        {'bard', 'elite_soldier', 'excel_r154', 'excel_r190'},
    '4732e5cfbe99bfb87211ce859e4535a35aed52c2c7dd69c14dda14fb8a44416d':
        {'elite_soldier', 'excel_r059', 'excel_r154', 'excel_r190'},
    '6c0942ed80ff9f5372b164a500a7a4f5448535a1b5debbb3a8f3b04d1c1ecdea':
        {'bard', 'elite_soldier', 'excel_r154', 'excel_r190'},
    'f997fb347daff24b28737b1e49b5997e83205a005211f8b4f55989dda6a0e57d':
        {'bard', 'elite_soldier', 'excel_r155'},
    'd2561d4ca7ce4cbb3663b298e5bfaa24036a1b612bffa48c0f26a02615fc706c':
        {'bard', 'elite_soldier', 'excel_r155'},
    'dd634c39ef4315aa5b18530d765e3260d1080fe54332a44545404eddabfd4fa1':
        {'bard', 'elite_soldier', 'excel_r155'},
    '1c9107f2cbd8771f83b422538271082a5e5a35af3c2ff18f3a8925979bdf7919':
        {'elite_soldier', 'excel_r155'},
    '4bf7042ad1b1e5020b0e8f2a195a6502d27079dfb1d1fc9a0cd6616ac5c5ce18':
        {'elite_soldier', 'excel_r155'},
    'e0a1290e9c29aa3570aab1fabec5f5fd1d48c9d066e77b2fcb19b7b1e424337d':
        {'elite_soldier', 'excel_r155'},
    '74ee847ddf39202d748d15fd9a189b91c12f462d5220cc151a5021128935084f':
        {'bard', 'elite_soldier', 'excel_r102', 'excel_r155'},
    '66db2ec1faa29ee031159e5eb58eed6dd296a33e28619a17410f197b54b45808':
        {'bard', 'elite_soldier', 'excel_r047', 'excel_r055', 'excel_r155'},
    '7f421e359bd5f572ceba1975a42716a53e9668f483aa49567b45a407239f3472':
        {'bard', 'elite_soldier', 'excel_r151'},
    '49af898620da7666df8a03a03f66c8b5348f3c756eb973876cb5214e28c4e4b7':
        {'bard', 'elite_soldier', 'excel_r151'},
    '5655a9aff1339c01e288429c9d556bbde024a91c23de3c89b8d460b8936a9a59':
        {'bard', 'elite_soldier', 'excel_r151'},
    'bdf6a5eb945dbed30593597283cf0488369d15070fe1fbc81363a26100cf94ea':
        {'bard', 'elite_soldier', 'excel_r151'},
    'de3e3cccd5e4b013886e6675607b8d58049ab768ba0c4d844018e7bfa18a1871':
        {'bard', 'elite_soldier', 'excel_r151'},
    '14ebf639c416c40dc6890e7f3468f991638a30bb12bfe6e2602dddb80bc3513a':
        {'bard', 'elite_soldier', 'excel_r041', 'excel_r047', 'excel_r055', 'excel_r151'},
    'bb1b2989887a42ef4d2ec9d494a2f224b3e5f8c654044b0bb9480fd77a059b7':
        {'bard', 'elite_soldier', 'excel_r152'},
    '572d496616489f1fc61d2f25d2bfd4580fded76cc7f7794aa13b882277369127':
        {'bard', 'elite_soldier', 'excel_r152'},
    '31b75c0f7a0817cf361a521029164e97954464146aa7f9044006fbbcd5bfc811':
        {'bard', 'elite_soldier', 'excel_r152'},
    '14a3051c388def5d34fb247053da704f0342db22fb70a9a5fdf61d0645858033':
        {'bard', 'elite_soldier', 'excel_r152'},
    '7232c08463363bc91f95f1c1ab59898f3b5316aa8fa55f91cf840f4bab4eea0c':
        {'bard', 'elite_soldier', 'excel_r152'},
    '034a35d3c51ce7224e6b589df6e4b51f9c5797864f6666a9cdeb5370ed3b2b76':
        {'bard', 'elite_soldier', 'excel_r102', 'excel_r152'},
    'c45c4be142f5ae62e84c5186a2c3cdd1aef947e90d5cc81b080e6c8af1b2d666':
        {'elite_soldier', 'excel_r152'},
    '84bb2b4a66540d0e80521a6bc13eacb8ec0bbf49ffe9ec160b651adc0ca715d1':
        {'elite_soldier', 'excel_r152'},
    '68b4cc8993c1bb6ecee2306e6ac9cfddfe7064141a76436d734a4660ecd':
        {'bard', 'elite_soldier', 'excel_r153'},
    '176864a8cc57ee919fd88e6f44edb64b177001b7ebcba259bbe8c21c32a9064f':
        {'bard', 'elite_soldier', 'excel_r153'},
    'f421eff0d65d454437246351ab004cb629a2b4727f38860d883aef41351d429a':
        {'elite_soldier', 'excel_r153'},
    '1671ad65c00d5acc987e77e9b3262e01eba63fed6e0cc78faa62effeeecee6d0':
        {'elite_soldier', 'excel_r153'},
    'ded8b56c83cba382f2247251ee17557c58c36fa7e83e3f92e69977e68f855b91':
        {'elite_soldier', 'excel_r153'},
    'ccb3af15e6521232b4a9d319e2bc71ddf26c6a2d47fa7e7e0da3cbdd2988014b':
        {'elite_soldier', 'excel_r153'},
    '89d7cb5bda8da08d15fc3224d06130b7b99f6d8e6fd64450b313c910f0cf6b4e':
        {'excel_r150', 'elite_soldier'},
    '448a01ff85a6da80109d5d7ca8348e5516dee0d5018b7f1521802a9b124f0f81':
        {'excel_r150', 'elite_soldier'},
    '53082ce12467ec20ebe3c1e802c083b0cd7f6e73d0d6a29c7779ca303644b469':
        {'excel_r150', 'excel_r102', 'elite_soldier'},
    '669bc17e58c213fe1d9a7c813afb4052c549120ba406b2d1f649f941d4662ffa':
        {'excel_r150', 'excel_r041', 'excel_r047', 'excel_r055', 'elite_soldier'},
    '53a1fa3c1a8ee9e2e8db6dddfa5826f1e7929bbd3bb50b8c50866ef66938a4ca':
        {'elite_soldier', 'excel_r149', 'lava_dragon_hawk'},
    '10d2c97701c670d26781396315449e2fa9b1daa00e5af22cba3a5be0fe92ca14':
        {'elite_soldier', 'excel_r149'},
    '3bf321442f842a876aa125951887f25ace66e08f7f8141cd0f07814b4176cb9d':
        {'elite_soldier', 'excel_r149', 'lava_dragon_hawk'},
    '9093a6d1015b3774d0fb12423e512c510501fb213f1abeea7244a1b6c5ffc558':
        {'elite_soldier', 'excel_r149', 'lava_dragon_hawk'},
    '8b618c2fa241293e3a5d2e9c288ccb7d52385a639802c87f6f344806f40bcd70':
        {'elite_soldier', 'excel_r149'},
    '570a09c2ebc98350910e5108b95d6d0c643764477763788d313665cfa7aa1b4d':
        {'elite_soldier', 'excel_r149', 'lava_dragon_hawk'},
    '5df1527d0c66c2491a17a6cb3d20fe2a639f48dbc279919828c0058679434633':
        {'elite_soldier', 'excel_r149'},
    'ed10fbe26bc28a17c60bbf2d4446591220694cf67517b5cc437c8e1fb7c4c06a':
        {'excel_r224', 'elite_soldier'},
    'd81fff2fc8c7fb6c8af9ef6b48162472d6500c4196e5651fdf73f2fdb61f8391':
        {'excel_r224', 'elite_soldier'},
    'e8d786c0edcb4bbf385de30afd114a726b329c474be88e88573245186dd43b74':
        {'excel_r224', 'excel_r102', 'elite_soldier'},
    '0af7be4c95e2fbe39f9466b507213934a3801ea2640acc26adb403ab3b4ed123':
        {'excel_r224', 'excel_r041', 'excel_r047', 'excel_r055', 'elite_soldier'},
    '0a09c9f678eba5f7bed3c636507df9f9aa22a7304172b2b1681606996f5bdcc5':
        {'excel_r078', 'elite_soldier', 'bard'},
    '3cc60dd706bf9b71d47e01ac847b3d5923d5408c2e6c718a531b90abe1e516b5':
        {'excel_r078', 'excel_r053', 'elite_soldier'},
    '37d99aed3097c1249c101631607b96d214dff7abe074903028330c356e67bde9':
        {'excel_r078', 'excel_r102', 'elite_soldier'},
    '3b4de682adc9b964963d9892581dd3dcc84f9b12965914a8dd6b94176ffb0505':
        {'excel_r222', 'excel_r221', 'elite_soldier', 'n', 'bard'},
    'f298df23f32b77ac0071c9441c1ca8dab6efe271adf5b38df32639990bce82e9':
        {'excel_r222', 'elite_soldier', 'n'},
    '9068047e250108705af811ba259fced3f2074be2671c7104507e9b112717770e':
        {'excel_r121', 'excel_r031', 'elite_soldier'},
    '836585f1f706185362bfc92b2078db085fc62bc128d552e6585efae068ff9b89':
        {'excel_r121', 'excel_r031', 'elite_soldier'},
    'b3f422c00b5bcce3be494626b472a0b84acc30f82b9b560e49c88fd74ef73a0b':
        {'excel_r108', 'excel_r102', 'elite_soldier'},
    '57644eede36fe6cebce3b320e2dd43b43d0ed429d6e11751b9d382cd32503e11':
        {'excel_r144', 'elite_soldier'},
    '8da803f74f2a912b1830ad5d7cc29cc96b04c663c05f8503a80c197f948e9bda':
        {'excel_r144', 'elite_soldier'},
    'f70eb148397136f04b49ce949d673c051726a4d7c34a3efa1a833764b504905d':
        {'excel_r144', 'excel_r031', 'elite_soldier'},
    '3f454eeaa77cfd6299ee6bd657ccc3691e148daacf107dc23e00b04c9c75e67d':
        {'excel_r144', 'excel_r031', 'elite_soldier'},
    '8d3f4c38f79602290a130e0ef6a151208594e077765952c040c713c7801ac36a':
        {'excel_r144', 'excel_r031', 'elite_soldier'},
    'bb4ab61dc7e37ed0e6a8b0a0fc0cc6bceeff0755474ee888421deb296eba18d0':
        {'excel_r144', 'excel_r031', 'elite_soldier'},
    '332ce39ebb4580afb4e028a400e6d45a10bdb68acd05b397189aa0cf1518825c':
        {'excel_r145', 'excel_r031', 'elite_soldier'},
    'baa1fdd88c50ab80e751cba5c4e682b14cdfe0dde5e328fbad7ef4b04edc0553':
        {'excel_r145', 'bard', 'elite_soldier'},
    '117f2c5d002ccae396ca99f420e4d9999d7ca56d0c4b690c0ae80632c60c0252':
        {'excel_r145', 'bard', 'elite_soldier'},
    '7387c49eb93a5115adc6ebc8fa99e37779e35cf4a9ee2997420333030e7c7432':
        {'excel_r145', 'excel_r031', 'elite_soldier'},
    '2e98138a405125e32071f99981f43e46a9a6a35679637829d207332da0d5444f':
        {'excel_r145', 'excel_r031', 'elite_soldier'},
    '427f8e96e285877840207110ff9876972c8e18a0aa89b9676dfb103ae370cce1':
        {'excel_r146', 'excel_r031', 'elite_soldier'},
    'f5390ddb81ddb824bb06ecae8334eb3b1d82851e49ac1577245e6e35a3ff8f0c':
        {'excel_r146', 'excel_r145', 'excel_r031', 'elite_soldier'},
    'da9402f66a55f5d67d99432f03f1346350b591ea9da6c6c576ea32c1978887cb':
        {'excel_r146', 'elite_soldier', 'n'},
    '328c4e5d1d1957584e6ff88087fc6471fa3498ff9944c6caa67d92ce24d1da04':
        {'excel_r146', 'excel_r145', 'elite_soldier'},
    '516a6b00e95b1ff885262460858de923e04c91289730d6210ce9c0ae0e0144a8':
        {'excel_r147', 'excel_r031', 'elite_soldier'},
    'e951e98ed066cb7c22a31736780e7f5fa62f8bc68fde9193bc622307ad5ced3e':
        {'excel_r147', 'excel_r031', 'elite_soldier'},
    '9bce5056ee2e4476bf170660ccb7caa0067ae8be4dec0ad5bb2b786bbcb7d83c':
        {'excel_r147', 'excel_r031', 'elite_soldier'},
    '671d5df98ff6dc18b2ee0b637698777d738f678bd7bcee455c4462de5f73fddf':
        {'excel_r147', 'excel_r031', 'elite_soldier'},
    'f0835f5bd0f33e5b09cb70a34a55f893d643eb51142c841c0baee7e0542feefd':
        {'excel_r147', 'excel_r031', 'elite_soldier'},
    'd38b8b027c13ac1635b184b1bcf95b60efd65486c58d62295b814889be406ccd':
        {'excel_r148', 'excel_r031', 'elite_soldier'},
    '889a5c8574912835e7d9893640acee8281b0cfcd6ef486c9f8eacaca3d004742':
        {'excel_r148', 'excel_r031', 'elite_soldier'},
    '37f8314bd1626a4c0a1750ded0e0d34dfc512e799efe2ac932a25f84328b7503':
        {'excel_r148', 'excel_r102', 'elite_soldier'},
    '5085324fcc20483c7e91e8800f62f8343fad69490ecc8fa84f6aea3dae7a0fba':
        {'excel_r148', 'excel_r031', 'elite_soldier'},
    'c052184f5ec58bc8c5485b3e4c24666605b64fc686f44031f38e56bec5db6b72':
        {'excel_r148', 'excel_r102', 'elite_soldier'},
    '25a1e9d92077c0ae5c20de2a89d940736a5291e0e905d08faa910fcac8502f8e':
        {'excel_r148', 'excel_r102', 'elite_soldier'},
    '1de3f4e65589ec590e4124d3eb504c58253cb88a345396e86b77a5142ed632b1':
        {'excel_r148', 'excel_r102', 'elite_soldier'},
    '900146aa1c9e2a2c2132a1affe27e54a6af7069e95f6386b0dc152bf51766f49':
        {'excel_r148', 'excel_r041', 'excel_r047', 'excel_r055', 'elite_soldier'},
}
STOP_BATCH = {'guard_unavailable', 'worker_exit_unconfirmed', 'memory_limit', 'system_commit_high',
              'physical_memory_low', 'coordinator_memory_high', 'resource_probe_failed', 'executor_error',
              'source_changed'}


def system_stop():
    system = system_resources()
    if not system.get('available'):
        return 'resource_probe_failed'
    return pressure_reason({'system': system, 'coordinator': process_memory()}, {})


def run_one(spec, directory, deadline):
    group = ChildGroup(memory_mb=768, workers=1, cpu_percent=5)
    child = None
    try:
        if not group.limits['hard_limits']:
            return dict(status='guard_unavailable')
        reason = system_stop()
        if reason:
            return dict(status=reason)
        if time.monotonic() >= deadline:
            return dict(status='timeout', phase={'phase': 'startup'})
        # All writable game stores and relative output paths belong to this request.
        env = {key: str(directory / filename) for key, filename in {
            'WUJIANG_ANALYTICS_DB': 'analytics.sqlite3', 'WUJIANG_AUTH_DB': 'auth.sqlite3',
            'WUJIANG_MATCH_HISTORY_DB': 'history.sqlite3', 'WUJIANG_SETTINGS_PATH': 'settings.json',
            'WUJIANG_AUTOCHESS_DIR': 'autochess', 'WUJIANG_STRATEGY_DB': 'strategy.sqlite3',
            'WUJIANG_STRATEGY_BACKUP_DIR': 'backups', 'WUJIANG_TENDENCY_LOG_PATH': 'tendency.jsonl',
        }.items()}
        child = start_child(ROOT, spec, directory, group, working_directory=directory, environment=env)
        process = child['process']
        reason = 'guard_unavailable' if child.get('startup_error') else None
        while not reason and process.poll() is None:
            if time.monotonic() >= deadline:
                reason = 'timeout'
            elif group.memory_exceeded(process):
                reason = 'memory_limit'
            else:
                reason = system_stop()
            if not reason:
                try:
                    process.wait(timeout=max(0, min(.25, deadline - time.monotonic())))
                except subprocess.TimeoutExpired:
                    pass
        if reason or group.memory_exceeded(process):
            stop_child(child)
            return dict(status=reason or 'memory_limit', phase=read_json(directory / 'progress.json', {}))
        result = read_json(directory / 'result.json', {})
        status = result.get('status', 'error')
        if str(result.get('error', '')).startswith('MemoryError'):
            status = 'memory_limit'
        if process.returncode and status in ('ok', 'blocked'):
            status = 'error'
        return dict(status=status, exit_code=process.returncode,
                    observed=result, phase=read_json(directory / 'progress.json', {}))
    finally:
        try:
            if child:
                stop_child(child)
        finally:
            group.close()
            if child:
                try:
                    child['process'].wait(timeout=1)
                except subprocess.TimeoutExpired as exc:
                    raise ChildProcessError('Worker exit unconfirmed after closing the job') from exc


def dimensions(spec, result):
    status = result['status']
    rule_status = status if spec['kind'] == 'rule_case' else 'not_tested'
    ai_status = status if spec['kind'] in ('skill', 'full') else 'not_measured'
    runtime_status = ('executed' if status in ('ok', 'mismatch', 'blocked')
                      and 'observed' in result else status)
    return dict(rule_expectation=rule_status, ai_usage=status if spec.get('ai_choice') else 'not_tested',
                ai_timing=ai_status, runtime=runtime_status)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def file_digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_stamps(paths):
    stamps = {}
    for path in paths:
        try:
            state = path.stat()
            stamps[path] = (state.st_size, state.st_mtime_ns)
        except OSError:
            stamps[path] = None
    return stamps


def receipt_versions(context, request, directory, packet, *, target_version=None, receipt_sha256=None):
    # The two entry-size fixes affect only the starting layout for a named
    # rider. A signed fixture contains the actual registrations placed.
    path = directory / 'fixture.json'
    digest = packet.get('artifacts', {}).get('fixture.json')
    codes = None
    if digest and path.is_file() and file_digest(path) == digest:
        board = read_json(path, {})
        roster = board.get('roster', [])
        if (board.get('actor_code') == request.get('hero') and len(roster) == request.get('units')
                and all(isinstance(unit.get('code'), str) for unit in roster)):
            codes = {unit['code'] for unit in roster}
        elif board.get('actor_code') == request.get('hero') and board.get('actual_units') == request.get('units') == 30:
            snapshot_hash = packet.get('artifacts', {}).get('input.pkl.gz')
            if snapshot_hash and artifacts_intact(directory, {'input.pkl.gz': snapshot_hash}):
                codes = FIXED_OPPORTUNITY_ROSTERS.get(board.get('input_sha256'))
    revival_timing_unchanged = False
    split_bond_unchanged = False
    observed = packet.get('result', {}).get('observed', {})
    stats = observed.get('prediction_statistics')
    # A standard board without the changed revival or death paths can still
    # use a sample that actually took the ordinary prediction path.
    if request['kind'] in ('skill', 'full') and codes is not None:
        input_hash = packet.get('artifacts', {}).get('input.pkl.gz')
        if input_hash and artifacts_intact(directory, {'input.pkl.gz': input_hash}):
            try:
                raw = gzip.decompress((directory / 'input.pkl.gz').read_bytes())
            except (OSError, EOFError):
                pass
            else:
                raw_hash = hashlib.sha256(raw).hexdigest()
                if raw_hash == board.get('input_sha256'):
                    split_bond_unchanged = ((b'SynergyField' not in raw and b'SynergyStatus' not in raw)
                        or (request.get('skill') == 'chess_synergy_pierce' and raw_hash in SWORD_ONLY_TIMING_INPUTS))
                    revival_timing_unchanged = (bool(stats)
                        and not (request.get('hero') == 'excel_r222' and request.get('skill') in (None, 'electronic_repair'))
                        and not stats.get('native_preparation_sessions')
                        and not any(value for key, value in stats.items()
                                    if key.startswith('area_reuse_') and key.endswith('_hits'))
                        and b'no_recovery' not in raw and '金枪禁疗'.encode() not in raw)
    return eligible(context, request, codes, target_version=target_version,
                    revival_timing_unchanged=revival_timing_unchanged,
                    split_bond_unchanged=split_bond_unchanged, receipt_sha256=receipt_sha256)


def receipt_context(context, packet):
    recorded = packet.get('machine')
    current = context.get('machine')
    if not recorded or not current or recorded == current:
        return context
    previous_os = WINDOWS_PREVIOUS_BUILD.get(current.get('os'))
    if (previous_os and recorded == current | {'os': previous_os}
            and packet.get('worker_limits') == LIMITS):
        return context['versions_for_os'](previous_os)
    return None


def receipt_identity_matches(context, request, directory, packet, entry, test_digest):
    context = receipt_context(context, packet)
    if context is None:
        return False
    signed = packet.get('runtime_sha256')
    receipt_sha256 = entry.get('audit_sha256')
    if signed and fingerprint([entry['key'], signed, test_digest]) == entry['identity']:
        return (signed == context['validity'] or
                bool(receipt_versions(context, request, directory, packet, target_version=signed,
                                      receipt_sha256=receipt_sha256)))
    # The historical runtime is always a hexadecimal SHA-256. Reuse the
    # encoded request and dependency fields while checking alternate versions.
    marker = '@historical-runtime@'
    encoded = json.dumps([entry['key'], marker, test_digest], sort_keys=True, ensure_ascii=True)
    prefix, suffix = encoded.split(marker, 1)
    beginning = hashlib.sha256(prefix.encode())
    tail = suffix.encode()
    for version in receipt_versions(context, request, directory, packet, receipt_sha256=receipt_sha256):
        digest = beginning.copy()
        digest.update(version.encode())
        digest.update(tail)
        if digest.hexdigest() == entry['identity']:
            return True
    return False


def source_context():
    rule_paths = [ROOT / 'docs' / name for name in ('通用规则.md', '通用技能和特性说明.md', '新武将规则答复.md')]
    binaries = list(map(Path, native_binaries(ROOT)))
    guarded = {p for p in source_files(ROOT) if p.relative_to(ROOT).parts[0] in ('src', 'tests', 'data')}
    guarded.update([*binaries, *rule_paths, ROOT / 'run.py', Path(__file__), CASES,
                    ROOT / 'docs/武将设计思想.json', ROOT / 'docs/hero-audit-decisions.xlsx'])
    stamps = input_stamps(guarded)
    identity, files = source_identity(ROOT)
    runtime = {name: value for name, value in files.items()
               if name.startswith(('src/', 'data/')) or name in ('run.py', 'tools/audit_hero_case.py')}
    for path in [*binaries, *rule_paths]:
        runtime[path.relative_to(ROOT).as_posix()] = file_digest(path)
    machine = dict(name=platform.node(), cpu=os.environ.get('PROCESSOR_IDENTIFIER'), processors=os.cpu_count(),
                   arch=platform.machine(), os=platform.platform(), python=sys.version)
    # A reporting/CLI edit doesn't change a worker. Fingerprint the actual
    # supervisor and probes, in addition to every game/worker source above.
    coordinator = 'tools/audit_hero_case.py'
    run_hash = hashlib.sha256(inspect.getsource(run_one).encode()).hexdigest()
    runtime[coordinator] = fingerprint([run_hash, inspect.getsource(system_stop)])
    worker_file, current_worker, bounded_worker = WATCHDOG_ONLY_CHANGE
    if runtime.get(worker_file) == current_worker:
        runtime[worker_file] = bounded_worker
    ai_env = {k: v for k, v in os.environ.items() if k.startswith('WUJIANG_AI_')}
    god_file, god_release, _ = GREAT_GOD_CHANGES[0]
    legacy_supervisor = (run_hash == '9a3bef6f2b5096ee3e72746a34561be47624131c3b984d0ec8caa18c93f53e45'
                         and fingerprint(inspect.getsource(system_stop)) == LEGACY_PROBE)
    if input_stamps(guarded) != stamps:
        raise RuntimeError('Audit inputs changed while the version was being read')

    @cache
    def versions_for_os(os_name):
        context = dict(runtime=runtime, machine=machine | {'os': os_name}, limits=LIMITS, ai_env=ai_env)
        prior = []
        supervisor_versions = [{}]
        if runtime.get(god_file) == god_release:
            prior.append(fingerprint(context | {'runtime': runtime | {god_file: GOD_CHECKPOINT_METHOD_ONLY}}))
        if legacy_supervisor:
            prior.append(fingerprint(context | {'runtime': runtime | {coordinator: LEGACY_COORDINATOR}}))
            supervisor_versions.append({coordinator: LEGACY_COORDINATOR})

        @cache
        def historical_versions():
            return alternate_contexts(context, fingerprint, supervisor_versions)

        @cache
        def historical_index():
            index = {}
            for version, changes in historical_versions():
                index.setdefault(version, []).append(changes)
            return index

        @lru_cache(maxsize=12)
        def historical_filtered(rejected_paths, rejected_pair):
            return tuple(version for version, paths in historical_versions()
                         if rejected_paths.isdisjoint(paths) and (not rejected_pair
                             or not rejected_pair.issubset(paths)))

        return dict(validity=fingerprint(context), compatible=prior, conditional_versions=historical_versions,
                    historical_index=historical_index, historical_filtered=historical_filtered)

    return dict(**versions_for_os(machine['os']), source_sha256=identity, machine=machine,
                input_stamps=stamps, versions_for_os=versions_for_os,
                tests={name: value for name, value in files.items() if name.startswith('tests/')})


def hero_budget_seconds(state, *, bounded=False):
    extra = state.get('budget_extension', {}).get('seconds', 0)
    if type(extra) is not int or extra < 0:
        raise ValueError('Invalid approved extension in audit checkpoint')
    return math.inf if not bounded and state.get('uncapped_time') is True else HERO_SECONDS + extra


def state_for(root, hero):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', hero):
        raise ValueError('Invalid registry code')
    path = root / 'heroes' / (hero + '.json')
    if path.exists():
        state = json.loads(path.read_text(encoding='utf-8'))
        used = state['used_seconds']
        if state['hero'] != hero or not math.isfinite(used) or not 0 <= used <= hero_budget_seconds(state):
            raise ValueError(f'Invalid audit checkpoint: {path}')
    else:
        state = dict(hero=hero, used_seconds=0, active=None, attempts=[])
    if state['active']:
        entry = state['active']
        audit_path = root / entry['directory'] / 'audit.json'
        if audit_path.exists():
            audit = json.loads(audit_path.read_text(encoding='utf-8'))
            settle_entry(state, entry, audit_path, audit)
        else:
            phase = read_json(audit_path.parent / 'progress.json', {})
            entry.update(status='interrupted', phase=phase)
            if entry.get('uncapped_time') is True:
                # After a coordinator crash the latest worker phase proves a
                # lower bound. Time while the coordinator was down is unknown.
                started = entry['started_monotonic']
                last = phase.get('monotonic', started)
                elapsed = max(0, last - started) if isinstance(last, (int, float)) and math.isfinite(last) else 0
                entry.update(elapsed_seconds=elapsed, elapsed_is_lower_bound=True)
                state['used_seconds'] = entry['prior_seconds'] + elapsed
            # The bounded path already debited the full unconfirmed lease.
            state['attempts'].append(entry)
            state['active'] = None
        atomic_json(path, state)
    return path, state


def settle_entry(state, entry, path, audit):
    used = entry['prior_seconds'] + audit['charged_seconds']
    if entry.get('uncapped_time') is True:
        state['used_seconds'] = used
        entry['elapsed_seconds'] = audit['elapsed_seconds']
    else:
        state['used_seconds'] = min(hero_budget_seconds(state, bounded=True), used)
    entry.update(status=audit['result']['status'], audit_sha256=file_digest(path), dependencies=audit.get('dependencies', {}),
                 phase=audit['result'].get('phase', {}))
    state['attempts'].append(entry)
    state['active'] = None


def worker_limit(spec):
    return 12 if spec['kind'] == 'rule_case' and not (spec.get('ai_choice') or spec.get('trigger_timing')) else 8


def artifacts_intact(directory, hashes):
    return all((directory / name).is_file() and file_digest(directory / name) == digest
               for name, digest in hashes.items())


def existing_sample(root, state, spec, context):
    """Count valid observations on the same saved position; older receipts can hold two timings."""
    board = spec.get('original_input_sha256')
    if not board or spec['kind'] not in ('skill', 'full') or spec.get('diagnostic'):
        return None
    wanted = spec.get('sample_number', 1)
    if wanted not in (1, 2, 3):
        raise ValueError('An input can have at most three timed observations')
    observed = 0
    for attempt in state['attempts']:
        if attempt['kind'] != spec['kind'] or attempt['status'] != 'ok' or attempt.get('case') != spec.get('skill'):
            continue
        folder = root / attempt['directory']
        receipt = folder / 'audit.json'
        if not receipt.is_file() or file_digest(receipt) != attempt.get('audit_sha256'):
            continue
        packet = read_json(receipt, {})
        old = packet['request']
        result = packet['result'].get('observed', {})
        if (packet.get('runtime_sha256') != context['validity'] or result.get('input_sha256') != board
                or old.get('diagnostic') or any(old.get(k) != spec.get(k) for k in ('scenario', 'units', 'seed'))
                or (spec.get('original_witness') and result.get('witness') != spec['original_witness'])
                or not artifacts_intact(folder, packet.get('artifacts', {}))):
            continue
        observed += len(result.get('samples_ms', []))
        if observed >= wanted:
            return dict(status='skipped', previous='ok', directory=attempt['directory'])
    if wanted > observed + 1:
        return dict(status='missing_prior_sample')
    return None


def signed_timeout(root, entry):
    if entry['status'] != 'timeout' or entry.get('uncapped_time') or not entry.get('audit_sha256'):
        return None
    path = root / entry['directory'] / 'audit.json'
    if not path.is_file() or file_digest(path) != entry['audit_sha256']:
        return None
    receipt = read_json(path, {})
    return receipt if (receipt.get('result', {}).get('status') == 'timeout'
                       and artifacts_intact(path.parent, receipt.get('artifacts', {}))) else None


def recorded_test_digest(root, entry, test_file):
    path = root / entry['directory'] / 'audit.json'
    if not path.is_file() or file_digest(path) != entry.get('audit_sha256'):
        return None
    receipt = read_json(path, {})
    signature = [entry['key'], receipt.get('runtime_sha256')]
    digest = entry.get('test_sha256') or receipt.get('dependencies', {}).get(test_file)
    if digest and entry['identity'] == fingerprint([*signature, digest]):
        return digest
    # Old bounded timeouts lacked worker dependency fields. Verify the
    # selected archived source hash against the original runtime identity.
    return next((p.stem for p in (root / 'test-sources').glob('*.py')
                 if entry['identity'] == fingerprint([*signature, p.stem]) and file_digest(p) == p.stem), None)


def uncapped_retry(root, state, spec, context, attempts, timeouts, key, test_file):
    """Allow one documented recovery from an interrupted or bounded lease."""
    parent = timeouts[0]
    previously_retried = any(a.get('retry_of') == parent['directory'] for a in state['attempts'])
    if (len(timeouts) == 1 and parent['status'] == 'interrupted' and parent.get('uncapped_time') is True
            and parent.get('elapsed_is_lower_bound') is True and not parent.get('audit_sha256')
            and not parent.get('retry_of') and not previously_retried
            and parent['identity'] == fingerprint([key, context['validity'], context['tests'].get(test_file)])):
        old = read_json(root / parent['directory'] / 'request.json', {})
        if old.get('uncapped_time') is True and fingerprint({
            name: value for name, value in old.items() if name not in {'timeout', 'uncapped_time'}
        }) == key:
            return parent, 'interruption_recovery'
    receipt = signed_timeout(root, parent)
    if receipt is None:
        return None
    old = receipt['request']
    if (len(timeouts) == 1 and spec['kind'] in ('skill', 'full') and spec.get('original_input_sha256')
            and parent['key'] == key and not parent.get('retry_of')
            and not previously_retried):
        grant = parent['grant_seconds']
        requested = parent.get('requested_seconds')
        truncated = (grant < requested if requested is not None else
                     grant < worker_limit(spec) and any(
                         math.isclose(parent['prior_seconds'] + grant, cap, abs_tol=1e-8)
                         for cap in (HERO_SECONDS, hero_budget_seconds(state, bounded=True))))
        if (truncated and old.get('timeout') == grant
                and receipt_identity_matches(context, spec, root / parent['directory'],
                                              receipt, parent, context['tests'].get(test_file))):
            return parent, 'budget_truncation'
    prior_timeouts = {t['directory'] for t in timeouts}
    if (spec['kind'] != 'rule_case' or old.get('test') != spec.get('test')
            or any(a.get('uncapped_time') and a.get('retry_of') in prior_timeouts for a in state['attempts'])):
        return None
    current_test = context['tests'].get(test_file)
    old_test = recorded_test_digest(root, attempts[0], test_file)
    if (current_test and old_test and old_test != current_test
            and not same_test(root, ROOT, test_file, old_test, current_test, spec['test'])):
        return parent, 'fixture_correction'
    return None


def dispatch(root, spec, context, batch_deadline=math.inf, *, retry_reason=None, uncapped_time=False):
    """Caller holds the exclusive audit lock. Only actual worker leases debit a hero."""
    hero = spec.get('hero') or '_catalog'
    path, state = state_for(root, hero)
    stamps = context.get('input_stamps', {})
    if input_stamps(stamps) != stamps:
        return dict(status='source_changed')
    limit = worker_limit(spec)
    if uncapped_time and spec.get('timeout') is not None:
        raise ValueError('Uncapped dispatch cannot specify a worker timeout')
    requested = None if uncapped_time else spec.get('timeout', limit)
    if not uncapped_time and not 0 < requested <= limit:
        raise ValueError(f'Invalid timeout {requested} for {spec["kind"]}')
    semantic = {k: v for k, v in spec.items() if k not in {'timeout', 'uncapped_time'}}
    key = fingerprint(semantic)
    test_file = 'tests/' + spec.get('test', '').split('.')[0] + '.py'
    identity = fingerprint([key, context['validity'], context['tests'].get(test_file)])
    if reuse := existing_sample(root, state, spec, context):
        return reuse
    attempts = []
    annotations = {'keywords', 'assertions', 'mapping_pending', 'ai_choice', 'timeout', 'uncapped_time'}
    for entry in reversed(state['attempts']):
        if entry['kind'] != spec['kind'] or entry.get('case') != (spec.get('case_id') or spec.get('skill')):
            continue
        audit_path = root / entry['directory'] / 'audit.json'
        if entry['key'] != key:
            if spec['kind'] != 'rule_case' or not audit_path.is_file():
                continue
            old = read_json(audit_path, {})
            if (old.get('elapsed_seconds', math.inf) > limit
                    and old.get('request', {}).get('uncapped_time') is not True) or {
                k: v for k, v in old.get('request', {}).items() if k not in annotations
            } != {k: v for k, v in spec.items() if k not in annotations}:
                continue
        attempts.append(entry)
        previous_tests = entry.get('dependencies', {})
        recorded_test = previous_tests.get(test_file, context['tests'].get(test_file))
        packet = read_json(audit_path, {}) if audit_path.is_file() else {}
        if (audit_path.is_file()
                and file_digest(audit_path) == entry.get('audit_sha256')
                and receipt_identity_matches(context, spec, audit_path.parent, packet, entry, recorded_test)
                and artifacts_intact(audit_path.parent, packet.get('artifacts', {}))
                and all(same_test(root, ROOT, name, digest, context['tests'].get(name), spec.get('test', ''))
                        for name, digest in previous_tests.items())):
            if entry['status'] not in STOP_BATCH | {'timeout', 'interrupted'}:
                return dict(status='skipped', previous=entry['status'], directory=entry['directory'])
    retry_reason = retry_reason.strip() if retry_reason else None
    if spec.get('retry_of'):
        parent = next((a for a in state['attempts'] if a['directory'] == spec['retry_of']), None)
        if not parent or parent['status'] not in ('timeout', 'interrupted') or parent.get('retry_of'):
            raise ValueError('A reduced retry must reference the first recorded timeout for this hero')
        if not retry_reason or any(a.get('retry_of') == parent['directory'] for a in state['attempts']):
            return dict(status='retry_held', directory=parent['directory'])
        original = read_json(root / parent['directory'] / 'request.json', {})
        if (spec['kind'], spec.get('skill'), spec.get('scenario')) != (
            original.get('kind'), original.get('skill'), original.get('scenario')
        ) or not 2 <= spec['units'] < original['units']:
            raise ValueError('A reduced diagnostic must preserve the task and decrease the board population')
    timeouts = [a for a in attempts if a['status'] in ('timeout', 'interrupted')]
    retry_parent, retry_kind = (timeouts[0] if timeouts else None), None
    if timeouts:
        if uncapped_time and retry_reason and not spec.get('retry_of'):
            authorized = uncapped_retry(root, state, spec, context, attempts, timeouts, key, test_file)
            if authorized:
                retry_parent, retry_kind = authorized
        if not retry_kind and (not retry_reason or len(timeouts) >= 2 or any(
                a['identity'] == fingerprint([a['key'], v, context['tests'].get(test_file)])
                for v in eligible(context, spec) for a in timeouts)):
            return dict(status='retry_held', directory=timeouts[-1]['directory'])
        if not retry_kind and any(a.get('retry_of') == retry_parent['directory'] for a in state['attempts']):
            return dict(status='retry_held', directory=retry_parent['directory'])
    grant = None
    if not uncapped_time:
        remaining = hero_budget_seconds(state, bounded=True) - state['used_seconds']
        if remaining <= 0:
            return dict(status='budget_exhausted')
        grant = min(requested, remaining)
        if batch_deadline - time.monotonic() < grant:
            return dict(status='batch_end')
    relative = 'cases/' + uuid4().hex
    directory = root / relative
    directory.mkdir(parents=True)
    request = dict(semantic, timeout=grant)
    if uncapped_time:
        request['uncapped_time'] = True
    if test_file in context['tests']:
        archive_test(root, ROOT, test_file, context['tests'][test_file])
    entry = dict(key=key, identity=identity, directory=relative, kind=spec['kind'],
                 case=spec.get('case_id') or spec.get('skill'), prior_seconds=state['used_seconds'],
                 grant_seconds=grant, retry_reason=retry_reason,
                 retry_of=spec.get('retry_of') or (retry_parent['directory'] if retry_parent else None),
                 requested_seconds=requested, test_sha256=context['tests'].get(test_file))
    if retry_kind:
        entry['retry_kind'] = retry_kind
    started = time.monotonic()
    state['active'] = entry
    if uncapped_time:
        state['uncapped_time'] = True
        entry.update(uncapped_time=True, started_monotonic=started)
    else:
        state['used_seconds'] += grant
    atomic_json(path, state)
    atomic_json(directory / 'request.json', request)
    try:
        # Leave headroom for the Windows wait quantization and termination.
        result = run_one(request, directory, math.inf if grant is None else started + max(0, grant - .06))
    except KeyboardInterrupt:
        if not uncapped_time:
            raise
        result = dict(status='interrupted')
    except ChildProcessError as exc:
        result = dict(status='worker_exit_unconfirmed', error=str(exc))
    except (OSError, RuntimeError) as exc:
        result = dict(status='executor_error', error=repr(exc))
    elapsed = time.monotonic() - started
    result.setdefault('phase', read_json(directory / 'progress.json', {'phase': 'startup'}))
    charged = elapsed if grant is None else (
        grant if result['status'] in ('timeout', 'worker_exit_unconfirmed') else min(grant, elapsed))
    if result['status'] not in STOP_BATCH and input_stamps(stamps) != stamps:
        result.update(raw_status=result['status'], status='source_changed')
    dependencies = {name: context['tests'].get(name) for name in result.get('observed', {}).get('test_modules', [])}
    artifacts = {name: file_digest(directory / name) for name in (
        'fixture.json', 'input.pkl.gz', 'settlement.json', 'charged.json', 'charged.pkl.gz', 'reaction.json', 'trigger.json',
        'form.json', 'form.pkl.gz', 'incoming.json', 'incoming.pkl.gz', 'control-settlement.json', 'control-reaction.json',
        'after.pkl.gz', 'opportunity.json', 'opportunity.pkl.gz', 'race.json', 'outcome.json',
        'profile.json', 'callgraph.pstats')
        if (directory / name).is_file()}
    audit = dict(request=request, result=result, dimensions=dimensions(request, result), artifacts=artifacts,
                 source_sha256=context['source_sha256'], runtime_sha256=context['validity'], validity=identity, machine=context['machine'],
                 dependencies=dependencies, worker_limits=LIMITS, elapsed_seconds=elapsed, charged_seconds=charged)
    audit_path = directory / 'audit.json'
    atomic_json(audit_path, audit)
    settle_entry(state, entry, audit_path, audit)
    atomic_json(path, state)
    return dict(status=result['status'], directory=relative, grant_seconds=grant, used_seconds=state['used_seconds'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hero', help='Registered hero code such as excel_r114')
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument('--case', help='Named source expectation in docs/hero-audit-cases.json')
    task.add_argument('--skill', help='Measure this skill in isolation')
    task.add_argument('--full', action='store_true', help='Measure standard AI choosing freely')
    task.add_argument('--inventory', action='store_true')
    task.add_argument('--catalog', action='store_true')
    task.add_argument('--saved', help='Replay the recorded request under this same ledger (cases/ID)')
    parser.add_argument('--retry-reason', help='Specific correction for one targeted retry after timeout')
    parser.add_argument('--reduce-to', type=int, help='Use fewer board units in one reduced diagnostic after --saved timeout')
    parser.add_argument('--compare-input', action='store_true',
                        help='Measure once on the exact retained baseline and verify ordered scores, choice and state')
    parser.add_argument('--profile-input', action='store_true', help='Profile the exact retained baseline separately')
    parser.add_argument('--on-board', help='Use the signed opportunity board from a saved rule case (cases/ID)')
    parser.add_argument('--settle-input', action='store_true', help='Resolve the selected action from the retained AI input')
    parser.add_argument('--against-result', help='Verify the settled state against an earlier --settle-input cases/ID')
    parser.add_argument('--two-more', action='store_true', help='Add two matched samples to a successful slow first measurement')
    parser.add_argument('--scenario', choices=SCENARIOS, default='mixed-contact')
    parser.add_argument('--seed', type=int, default=17)
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument('--timeout', type=float, help='Shorten the hard worker deadline in seconds')
    policy.add_argument('--uncapped-time', action='store_true',
                        help='No hero or case time limit. Keep the Windows CPU and memory guards.')
    args = parser.parse_args()
    if args.against_result and not args.settle_input:
        parser.error('--against-result requires --settle-input')
    if not args.catalog and not args.saved and not args.hero:
        parser.error('--hero is required for this task')
    kind = ('catalog' if args.catalog else 'rule_case' if args.case else
            'skill' if args.skill else 'full' if args.full else 'inventory')
    spec = dict(kind=kind, hero=args.hero, skill=args.skill, scenario=args.scenario,
                units=30, seed=args.seed, samples=1, clean_sample_only=True)
    if args.saved:
        if not re.fullmatch(r'cases/[0-9a-f]{32}', args.saved):
            parser.error('Expected cases/ID from this audit')
        spec = json.loads((CURRENT / args.saved / 'request.json').read_text(encoding='utf-8'))
        if args.hero and args.hero != spec.get('hero'):
            parser.error('Selected request belongs to another hero')
        spec.pop('timeout', None)
        spec.pop('uncapped_time', None)
        if spec.get('samples') == 2 and not (args.compare_input or args.settle_input or args.reduce_to or args.profile_input):
            args.two_more = True
    elif args.case:
        cases = json.loads(CASES.read_text(encoding='utf-8')).get(args.hero, {})
        if args.case not in cases and (CURRENT / 'roster.json').exists():
            cases = json.loads((CURRENT / 'roster.json').read_text(encoding='utf-8'))['heroes'][args.hero]['cases']
        if args.case not in cases:
            parser.error(f'Unknown expectation for {args.hero}: {args.case}')
        spec.update(cases[args.case], case_id=args.case)
    if args.on_board:
        if not re.fullmatch(r'cases/[0-9a-f]{32}', args.on_board) or not (args.skill or args.full):
            parser.error('--on-board requires cases/ID and an individual AI skill or full-selection request')
        folder = CURRENT / args.on_board
        packet = read_json(folder / 'audit.json', {})
        artifacts = packet.get('artifacts', {})
        if (packet.get('request', {}).get('hero') != args.hero or packet.get('result', {}).get('status') != 'ok'
                or not {'opportunity.json', 'opportunity.pkl.gz'} <= artifacts.keys()
                or not artifacts_intact(folder, artifacts)):
            parser.error('Saved opportunity belongs to another hero or lacks verified evidence')
        details = read_json(folder / 'opportunity.json', {})
        spec.update(input_file=str(folder / 'opportunity.pkl.gz'), original_input_sha256=details['input_sha256'],
                    opportunity=details['layout'])
    if args.reduce_to is not None:
        if not args.saved or not args.retry_reason or spec['kind'] not in ('skill', 'full'):
            parser.error('--reduce-to requires a saved AI timeout and a specific --retry-reason')
        spec = {k: v for k, v in spec.items() if k not in ('input_file', 'original_input_sha256', 'original_witness')}
        spec.update(retry_of=args.saved, units=args.reduce_to, samples=1, diagnostic=True)
    if args.compare_input or args.settle_input or args.two_more or args.profile_input:
        if not args.saved or args.reduce_to is not None or spec['kind'] not in ('skill', 'full'):
            parser.error('Select a saved successful baseline AI case')
        directory = CURRENT / args.saved
        baseline = read_json(directory / 'audit.json', {})
        measured = baseline.get('result', {}).get('observed', {})
        if (baseline.get('result', {}).get('status') != 'ok' or not measured.get('witness')
                or not measured.get('input_sha256') or 'input.pkl.gz' not in baseline.get('artifacts', {})
                or not artifacts_intact(directory, baseline['artifacts'])):
            parser.error('Baseline measurement or retained input lacks valid evidence')
        if args.profile_input:
            if args.compare_input or args.settle_input or args.two_more:
                parser.error('Profiling is a separate diagnostic case')
            spec.pop('sample_number', None)
            spec.pop('retry_of', None)
            spec.update(kind='profile', original_kind=spec['kind'], diagnostic=True,
                        samples=1, clean_sample_only=False, input_file=str(directory / 'input.pkl.gz'),
                        original_input_sha256=measured['input_sha256'], original_witness=measured['witness'])
        elif args.settle_input:
            if args.compare_input or args.two_more:
                parser.error('Settlement and selection are different cases')
            chosen = measured.get('chosen_action') or (measured.get('best_candidate') or {}).get('payload')
            if not chosen:
                parser.error('The retained case has no recorded selection')
            spec = dict(kind='rule_case', hero=spec['hero'], skill=spec.get('skill'), scenario=spec['scenario'],
                        units=spec['units'], seed=spec['seed'], samples=1, clean_sample_only=True,
                        case_id='resolve-' + directory.name, test='hero_audit_same_action.SameAction.resolve',
                        source='已保留棋局和标准AI的实际选招', expected='正式执行到连锁结束，记录完整棋局、全局随机态和编号。',
                        board_file=str(directory / 'input.pkl.gz'), board_sha256=measured['input_sha256'], payload=chosen)
            if args.against_result:
                if not re.fullmatch(r'cases/[0-9a-f]{32}', args.against_result):
                    parser.error('Expected a cases/ID for the earlier settlement')
                before_dir = CURRENT / args.against_result
                before = read_json(before_dir / 'audit.json', {})
                if (before.get('result', {}).get('status') != 'ok' or
                        'after.pkl.gz' not in before.get('artifacts', {}) or
                        not artifacts_intact(before_dir, before['artifacts']) or
                        any(spec.get(k) != before['request'].get(k) for k in ('hero','board_sha256','payload'))):
                    parser.error('The indicated settlement must have the same board, actor and action')
                spec['reference_file'] = str(before_dir / 'after.pkl.gz')
        else:
            if args.two_more and (measured.get('first_ms', 0) <= 200 and not (args.compare_input or spec.get('comparison_of'))):
                parser.error('Additional timing needs a slow first sample or an optimization comparison')
            spec.pop('retry_of', None)
            spec.update(samples=1, input_file=str(directory / 'input.pkl.gz'),
                        original_input_sha256=measured['input_sha256'], original_witness=measured['witness'])
            if args.compare_input:
                spec['comparison_of'] = args.saved
    limit = worker_limit(spec)
    if args.uncapped_time:
        spec.pop('timeout', None)
    if args.timeout is not None:
        if not 0 < args.timeout <= limit:
            parser.error(f'--timeout must be greater than zero and at most {limit}')
        spec['timeout'] = args.timeout
    REPORTS.mkdir(parents=True, exist_ok=True)
    with RunLock(REPORTS / 'worker.lock'):
        context = source_context()
        if ((args.two_more or args.compare_input) and
                (baseline.get('machine') != context['machine'] or baseline.get('worker_limits') != LIMITS)):
            parser.error('Additional or comparison samples require the baseline machine, OS build and limits')
        if args.two_more:
            numbers = (1, 2, 3) if args.compare_input else (2, 3)
            for number in numbers:
                result = dispatch(CURRENT, spec | {'sample_number': number}, context,
                                  retry_reason=args.retry_reason, uncapped_time=args.uncapped_time)
                print(json.dumps(dict(sample_number=number, **result), ensure_ascii=False), flush=True)
                if result.get('previous', result['status']) != 'ok':
                    break
        else:
            result = dispatch(CURRENT, spec, context, retry_reason=args.retry_reason,
                              uncapped_time=args.uncapped_time)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result.get('previous', result['status']) == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
