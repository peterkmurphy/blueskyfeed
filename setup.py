#!/usr/bin/env python

from setuptools import find_packages, setup

setup(
    name="blueskyfeed",
    version="0.1.0",
    description="A Django app for displaying a cached Bluesky author feed.",
    author="Peter Murphy",
    author_email="peterkmurphy@gmail.com",
    url="https://github.com/peterkmurphy/blueskyfeed",
    packages=find_packages(),
    package_data={
        "blueskyfeed": [
            "templates/blueskyfeed/*.html",
            "static/blueskyfeed/css/*.css",
        ],
    },
    keywords="bluesky atproto django feed sidebar",
    license="LICENSE.txt",
    classifiers=[
        "Development Status :: 4 - Beta",
        "Environment :: Web Environment",
        "Framework :: Django",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: BSD License",
        "Programming Language :: Python",
        "Programming Language :: Python :: 3",
        "Operating System :: OS Independent",
        "Topic :: Internet :: WWW/HTTP :: Dynamic Content",
    ],
    long_description=open("README.md").read(),
    long_description_content_type="text/markdown",
    install_requires=["Django >= 5.2"],
    python_requires=">=3.12",
)
