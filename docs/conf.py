# Configuration file for the Sphinx documentation builder.
#
# This file only contains a selection of the most common options. For a full
# list see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Path setup --------------------------------------------------------------

# If extensions (or modules to document with autodoc) are in another directory,
# add these directories to sys.path here. If the directory is relative to the
# documentation root, use os.path.abspath to make it absolute, like shown here.
#
import os
import sys
from importlib.metadata import PackageNotFoundError, version as get_version

sys.path.insert(0, os.path.abspath('..'))


# -- Project information -----------------------------------------------------

project = 'pydactyl'
copyright = '2021, Ryan Kubiak'
author = 'Ryan Kubiak'

# The full version, including alpha/beta/rc tags
try:
    release = get_version('py-dactyl')
except PackageNotFoundError:
    release = '0.0.0.dev0'

# -- General configuration ---------------------------------------------------

# Add any Sphinx extension module names here, as strings. They can be
# extensions coming with Sphinx (named 'sphinx.ext.*') or your custom
# ones.
extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",
    "sphinx_rtd_theme",
    "sphinx_rtd_dark_mode"
]

default_dark_mode = True

# Add any paths that contain templates here, relative to this directory.
templates_path = ['_templates']

# Set default doc to index
master_doc = 'index'

# List of patterns, relative to source directory, that match files and
# directories to ignore when looking for source files.
# This pattern also affects html_static_path and html_extra_path.
exclude_patterns = ['_build', 'Thumbs.db', '.DS_Store']

# -- Options for HTML output -------------------------------------------------

# The theme to use for HTML and HTML Help pages.  See the documentation for
# a list of builtin themes.
#
html_theme = 'sphinx_rtd_dark_mode'

# Add any paths that contain custom static files (such as style sheets) here,
# relative to this directory. They are copied after the builtin static files,
# so a file named "default.css" will overwrite the builtin "default.css".
html_static_path = ['_static']

def autodoc_remove_class_signatures(app, what, name, obj, options, signature,
                           return_annotation):
    if what == "class":
        # Removes the call signature for Classes since most inherit from
        # PterodactylAPI.  Classes are only instantiated by PterodactylClient.
        return (None, None)

def setup(app):
    app.connect('autodoc-process-signature', autodoc_remove_class_signatures)