from setuptools import find_packages, setup

setup(
    name='pywebpass',
    version='2.1.1',
    packages=find_packages(),
    include_package_data=True,
    install_requires=[
        'flask',
        'pykeepass==4.1.1.post1',
        'requests',
        'systemd-logging',
    ],
    entry_points={
        'console_scripts': ['webpass-client=pywebpass.client.command:main'],
    },
 )
