// The shelf's flavor tags by group, with a color for each group.
// Used by the Shelf cards and the bottle edit page.
const FLAVOR_GROUPS = [
  { label: 'Tropical Fruit', tags: [
    {value:'banana',        label:'Banana'},
    {value:'pineapple',     label:'Pineapple'},
    {value:'mango',         label:'Mango'},
    {value:'coconut',       label:'Coconut'},
    {value:'passion-fruit', label:'Passion Fruit'},
    {value:'papaya',        label:'Papaya'},
    {value:'guava',         label:'Guava'},
    {value:'lychee',        label:'Lychee'},
    {value:'tropical-fruit',label:'Tropical Fruit (generic)'},
  ]},
  { label: 'Citrus', tags: [
    {value:'lemon',        label:'Lemon'},
    {value:'lime',         label:'Lime'},
    {value:'orange',       label:'Orange'},
    {value:'grapefruit',   label:'Grapefruit'},
    {value:'tangerine',    label:'Tangerine'},
    {value:'citrus-zest',  label:'Citrus Zest'},
  ]},
  { label: 'Stone & Other Fruit', tags: [
    {value:'peach',        label:'Peach'},
    {value:'apricot',      label:'Apricot'},
    {value:'cherry',       label:'Cherry'},
    {value:'plum',         label:'Plum'},
    {value:'apple',        label:'Apple'},
    {value:'pear',         label:'Pear'},
    {value:'berry',        label:'Berry'},
    {value:'strawberry',   label:'Strawberry'},
    {value:'raspberry',    label:'Raspberry'},
    {value:'grape',        label:'Grape'},
    {value:'melon',        label:'Melon'},
    {value:'green-fruit',  label:'Green Fruit (generic)'},
  ]},
  { label: 'Dried Fruit', tags: [
    {value:'raisin',       label:'Raisin'},
    {value:'date',         label:'Date'},
    {value:'fig',          label:'Fig'},
    {value:'prune',        label:'Prune'},
    {value:'currant',      label:'Currant'},
    {value:'dried-mango',  label:'Dried Mango'},
  ]},
  { label: 'Floral', tags: [
    {value:'floral',          label:'Floral'},
    {value:'rose',            label:'Rose'},
    {value:'jasmine',         label:'Jasmine'},
    {value:'violet',          label:'Violet'},
    {value:'orange-blossom',  label:'Orange Blossom'},
    {value:'lavender',        label:'Lavender'},
  ]},
  { label: 'Herbal & Vegetal', tags: [
    {value:'mint',         label:'Mint'},
    {value:'grassy',       label:'Grassy'},
    {value:'herbal',       label:'Herbal'},
    {value:'anise',        label:'Anise'},
    {value:'eucalyptus',   label:'Eucalyptus'},
    {value:'tobacco-leaf', label:'Tobacco Leaf'},
    {value:'vegetal',      label:'Vegetal'},
    {value:'sugarcane',    label:'Sugarcane'},
    {value:'agricole',     label:'Agricole'},
  ]},
  { label: 'Baking Spice', tags: [
    {value:'vanilla',      label:'Vanilla'},
    {value:'cinnamon',     label:'Cinnamon'},
    {value:'clove',        label:'Clove'},
    {value:'nutmeg',       label:'Nutmeg'},
    {value:'allspice',     label:'Allspice'},
    {value:'cardamom',     label:'Cardamom'},
    {value:'ginger',       label:'Ginger'},
  ]},
  { label: 'Heat & Pepper', tags: [
    {value:'black-pepper', label:'Black Pepper'},
    {value:'white-pepper', label:'White Pepper'},
    {value:'chili',        label:'Chili'},
    {value:'spicy-heat',   label:'Spicy Heat'},
  ]},
  { label: 'Sweet & Caramel', tags: [
    {value:'caramel',      label:'Caramel'},
    {value:'toffee',       label:'Toffee'},
    {value:'butterscotch', label:'Butterscotch'},
    {value:'molasses',     label:'Molasses'},
    {value:'honey',        label:'Honey'},
    {value:'brown-sugar',  label:'Brown Sugar'},
    {value:'maple',        label:'Maple'},
    {value:'malty',        label:'Malty'},
  ]},
  { label: 'Chocolate & Coffee', tags: [
    {value:'chocolate',     label:'Chocolate'},
    {value:'dark-chocolate',label:'Dark Chocolate'},
    {value:'cocoa',         label:'Cocoa'},
    {value:'coffee',        label:'Coffee'},
    {value:'espresso',      label:'Espresso'},
    {value:'mocha',         label:'Mocha'},
  ]},
  { label: 'Wood & Oak', tags: [
    {value:'oak',          label:'Oak'},
    {value:'cedar',        label:'Cedar'},
    {value:'leather',      label:'Leather'},
    {value:'tobacco',      label:'Tobacco'},
    {value:'resin',        label:'Resin'},
    {value:'char',         label:'Char'},
    {value:'sawdust',      label:'Sawdust'},
  ]},
  { label: 'Earth & Smoke', tags: [
    {value:'smoky',        label:'Smoky'},
    {value:'peaty',        label:'Peaty'},
    {value:'earthy',       label:'Earthy'},
    {value:'ash',          label:'Ash'},
    {value:'mineral',      label:'Mineral'},
    {value:'gunpowder',    label:'Gunpowder'},
  ]},
  { label: 'Funk & Ferment', tags: [
    {value:'funky',        label:'Funky'},
    {value:'overripe',     label:'Overripe'},
    {value:'barnyard',     label:'Barnyard'},
    {value:'acetone',      label:'Acetone'},
    {value:'wax',          label:'Wax'},
    {value:'solvent',      label:'Solvent'},
    {value:'ester',        label:'Ester'},
    {value:'rubber',       label:'Rubber'},
    {value:'petroleum',    label:'Petroleum'},
    {value:'bubblegum',    label:'Bubblegum'},
  ]},
  { label: 'Texture & Other', tags: [
    {value:'creamy',       label:'Creamy'},
    {value:'buttery',      label:'Buttery'},
    {value:'almond',       label:'Almond'},
    {value:'walnut',       label:'Walnut'},
    {value:'briny',        label:'Briny'},
    {value:'bitter',       label:'Bitter'},
    {value:'sour',         label:'Sour'},
    {value:'medicinal',    label:'Medicinal'},
    {value:'brioche',      label:'Brioche'},
    {value:'umami',        label:'Umami'},
    {value:'olive',        label:'Olive'},
  ]},
];

// Distinct accent color (R,G,B) per FLAVOR_GROUPS category, in the same order,
// so tasting-note categories stand out. Tuned for the dark theme.
const FLAVOR_GROUP_COLORS = [
  '235,190,70',   // Tropical Fruit  — gold
  '180,205,75',   // Citrus          — lime
  '235,120,120',  // Stone & Other Fruit — coral
  '200,120,70',   // Dried Fruit     — burnt orange
  '230,135,200',  // Floral          — pink
  '110,200,120',  // Herbal & Vegetal — green
  '225,175,90',   // Baking Spice    — amber
  '230,85,80',    // Heat & Pepper   — red
  '210,170,110',  // Sweet & Caramel — tan
  '160,110,85',   // Chocolate & Coffee — brown
  '150,170,120',  // Wood & Oak      — khaki
  '145,165,185',  // Earth & Smoke   — slate
  '180,140,230',  // Funk & Ferment  — purple
  '95,195,200',   // Texture & Other — teal
];
const FLAVOR_NEUTRAL_COLOR = '150,150,150';

// Map each known tag value → its category accent color (R,G,B string).
const FLAVOR_VALUE_COLOR = {};
FLAVOR_GROUPS.forEach(function(grp, i) {
  const c = FLAVOR_GROUP_COLORS[i] || FLAVOR_NEUTRAL_COLOR;
  grp.tags.forEach(function(t) { FLAVOR_VALUE_COLOR[t.value] = c; });
});
