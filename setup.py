"""Android build:  python3.13 setup.py bdist_apps --requirements-path requirements-android.txt
(see README_FA.md / .github/workflows/build-apk.yml)"""
from setuptools import setup

setup(
    name='CapsuleStrike',
    version='1.0.0',
    options={
        'build_apps': {
            'application_id': 'org.capsulestrike.game',
            'android_version_code': 1,
            'android_abis': ['arm64-v8a'],
            'platforms': ['android'],
            'gui_apps': {'capsulestrike': 'main.py'},
            'plugins': ['pandagles2'],
            'include_patterns': ['fonts/*.ttf'],
            'include_modules': {'*': ['arabic_reshaper', 'bidi', 'bidi.algorithm', 'six']},
        },
    },
)
