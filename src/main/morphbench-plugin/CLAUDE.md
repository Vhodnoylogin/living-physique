# Living Physique editor component

Follow the product rules in the Living Physique root. Keep the editor, its tests and its graph under the same owner. The editor is installed into Morphbench and builds from the enclosing product's locked C++ inputs. Keep it out of the game's distribution archive. Never duplicate the numerical implementation in JavaScript.

Use the public MorphbenchAddon SDK and scoped preview handles. Validate each profile before changing a preview. Invalidate outstanding requests when a preview closes. Generated archives and local configurations are ignored. Keep game assets, SDKs and tool output out of Git.
