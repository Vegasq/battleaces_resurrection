"""Stage the paired private AC map inputs in a new directory, outside Git."""
import argparse
import gzip
import hashlib
from pathlib import Path

from server.assets import verify_assets
from server.custom_maps import MAPS, load_custom_maps
from server.game_data import GameTemplate, canonical_gzip
from server.protobuf_wire import field_bytes, get_repeated_bytes

# Packed in this order. The client only reads embedded resources, never a
# filename, mesh or asset URL provided by a peer.
RENDER = {
    1: ('temple', 'AC', 'terrain.bin', '08a2314dfdb8350471809add4099f31562fa83fe5868ce9eca7a04039cb35bde'),
    2: ('dec14', 'AC2', 'even.bin', 'ef0c5f40d1ce30624c9693dfc928f8ef0b9c815285d5d3fe865b2f7979926dbb'),
}


def prepare(previews, assets, output):
    verify_assets(assets)
    output.mkdir(parents=True, exist_ok=False)
    expected_games = {}
    for map_id, (name, identity) in MAPS.items():
        root, layout, grid, expected = RENDER[map_id]
        folder = previews / root / layout
        compressed = (folder / 'revision.pb.gz').read_bytes()
        game = gzip.decompress(compressed)
        terrain = (previews / root / grid).read_bytes()
        render = terrain + b''.join((folder / leaf).read_bytes() for leaf in
                                    ('tr-pose.bin', 'tr-chart.bin', 'mounted-scenery.bin'))
        layout_bytes = canonical_gzip(field_bytes(1, terrain[4:]) + b''.join(
            field_bytes(2, action) for action in get_repeated_bytes(game, 2)))
        if (hashlib.sha256(layout_bytes).hexdigest() != identity or terrain[4:] not in game or
                hashlib.sha256(render).hexdigest() != expected):
            raise ValueError(f'GameData and presentation must match the approved layout for {name}')
        expected_games[map_id] = game
        (output / name).write_bytes(layout_bytes)
        (output / f'map-{map_id}.bin').write_bytes(render)
    template = GameTemplate.load(assets/'map-1v1.pb.gz', catalog_path=assets/'unit-catalog.json',
                                 descriptors_path=assets/'descriptors')
    for key, item in load_custom_maps(assets, template, output).items():
        if item.raw_game_data != expected_games[key]:
            raise ValueError('Local 1v1 template differs from the map authoring build')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('previews', 'assets', 'output'):
        parser.add_argument('--' + key, required=True, type=Path)
    prepare(**vars(parser.parse_args()))
