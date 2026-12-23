# ==============================================================================
# Hubli Smart Waste AI — Machine Learning Model Training & Evaluation Engine
# 
# Component 1: Logistic Regression for Waste Category Classification (Wet, Dry, Sanitary, Special-care)
# Component 2: Random Forest Classifier for Cleanup Priority Prediction (Low, Medium, High, Urgent)
#
# IMPORTANT NOTICE:
# SYNTHETIC DEMONSTRATION DATASET ONLY.
# These synthetic records are designed for academic prototype demonstration and
# interface testing in Hubballi urban scenarios. No verified Hubballi-specific
# field accuracy is claimed without empirical local municipal (HDMC) validation.
# ==============================================================================

import os
import joblib
import numpy as np
from collections import Counter
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.svm import LinearSVC
from sklearn.calibration import CalibratedClassifierCV
from sklearn.pipeline import Pipeline
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_validate
from sklearn.metrics import classification_report, confusion_matrix, accuracy_score, balanced_accuracy_score, f1_score

# ------------------------------------------------------------------------------
# Comprehensive Synthetic Demonstration Dataset (Hubballi Urban Waste Scenarios)
# 192 Balanced Records (48 Wet, 48 Dry, 48 Sanitary, 48 Special-care)
# Priority: Exactly 48 Low, 48 Medium, 48 High, 48 Urgent
# ------------------------------------------------------------------------------
TRAINING_DATA = [
    # ==================== WET WASTE (48 samples) ====================
    # --- Wet: Low (12 samples) ---
    ("Dry coconut shells and banana leaf plates discarded after temple puja in Bengeri", "Wet", "Low"),
    ("Fallen neem leaves and wet garden lawn sweepings gathered along Unkal lake promenade", "Wet", "Low"),
    ("Clean vegetable peels and melon rinds kept in compost bucket outside residence in Vidyanagar", "Wet", "Low"),
    ("Leftover tea powder grounds and coffee residue placed neatly outside tea stall on Station Road", "Wet", "Low"),
    ("Small heap of dry sugarcane bagasse mulch beside juice vendor cart near Chennamma circle", "Wet", "Low"),
    ("Fresh lawn grass clippings and dried tree branches trimmed from municipal park in Deshpande Nagar", "Wet", "Low"),
    ("Discarded boiled maize cobs and groundnut shells piled neatly beside street cart in CBT", "Wet", "Low"),
    ("Dry flower garlands and basil leaves left in clean basket outside temple entrance in Old Hubli", "Wet", "Low"),
    ("Fresh fruit peelings and tender coconut husks stacked tidily in domestic compost crate", "Wet", "Low"),
    ("Household vegetable trimmings and potato peelings kept in green kitchen bin awaiting collection", "Wet", "Low"),
    ("Pruned hedge cuttings and wet plant leaves swept into pile near residential garden gate", "Wet", "Low"),
    ("Clean crushed sugarcane fiber residue tied in gunny bag outside juice corner on Gokul road", "Wet", "Low"),

    # --- Wet: Medium (12 samples) ---
    ("Rotten tomatoes, cabbage leaves and vegetable discards piled near Janata Bazaar vegetable stall", "Wet", "Medium"),
    ("Domestic kitchen food leftovers and cooked rice placed in garbage bag outside apartment in Keshwapur", "Wet", "Medium"),
    ("Vegetable vendor discards including spoiled onions and leafy greens accumulating on footpath", "Wet", "Medium"),
    ("Spoiled milk packets and dairy carton residue discarded beside grocery store in Hosur", "Wet", "Medium"),
    ("Leftover fruit peels, spoiled papaya and watermelon rinds piled outside fruit stall at CBT", "Wet", "Medium"),
    ("Decomposing vegetable skins, rotten potatoes and household kitchen wet waste in residential alley", "Wet", "Medium"),
    ("Discarded cafeteria food scraps and wet grain leftovers in uncollected bin at educational campus", "Wet", "Medium"),
    ("Spoiled cooked sambar, food scraps and decomposing organic waste in uncollected roadside vat", "Wet", "Medium"),
    ("Rotten jackfruit, banana skins and spoiled market produce accumulating at street corner in Navanagar", "Wet", "Medium"),
    ("Decaying vegetable leaves and leftover food plate scraps outside tiffin center in Lingaraj Nagar", "Wet", "Medium"),
    ("Spoiled cooked food items and vegetable scraps accumulating outside catering unit in Gabbur", "Wet", "Medium"),
    ("Wet restaurant organic refuse and table scraps waiting for pickup behind dining hall in Vidyanagar", "Wet", "Medium"),

    # --- Wet: High (12 samples) ---
    ("Large pile of rotting vegetables and decomposing food emitting foul stench near Durgadbail entrance", "Wet", "High"),
    ("Rotten hotel banquet leftovers and spoiled cooked sambar dumped in open corner attracting stray cows", "Wet", "High"),
    ("Stinking organic food refuse and decomposing kitchen waste accumulating beside residential gate in Old Hubli", "Wet", "High"),
    ("Decaying food leftovers and poultry market vegetable discards festering under hot sun near market road", "Wet", "High"),
    ("Heavy wet kitchen refuse dumped outside school boundary wall causing severe bad odor for students", "Wet", "High"),
    ("Large mound of rotting organic food scraps attracting swarm of flies and stray dogs near residential tap", "Wet", "High"),
    ("Decomposing wet waste dump generating foul smell and black liquid seepage near bus stop in Keshwapur", "Wet", "High"),
    ("Spoiled food supplies and rotten fruits dumped illegally on road divider causing traffic slowdown", "Wet", "High"),
    ("Rotting meat scraps and fish market waste generating strong stench near market walkway in Janata Bazaar", "Wet", "High"),
    ("Severe accumulation of rotten restaurant food waste overflowing onto footpath near Chennamma circle", "Wet", "High"),
    ("Decomposing dairy leftovers and curdled milk waste creating unbearable stink outside apartment complex", "Wet", "High"),
    ("Stagnant puddle of decomposing food refuse and organic slurry attracting pests near commercial plaza", "Wet", "High"),

    # --- Wet: Urgent (12 samples) ---
    ("Massive pile of rotting hotel food waste dumped in stormwater drain causing sewage overflow into street", "Wet", "Urgent"),
    ("Stinking butcher shop meat offal, decaying fish waste and rotting poultry carcass dumped near drinking water line", "Wet", "Urgent"),
    ("Severely putrefying wet garbage with maggots crawling out onto main road near KIMS hospital entrance", "Wet", "Urgent"),
    ("Raw decomposing slaughterhouse refuse and rotting vegetable slurry completely choking public culvert in Gabbur", "Wet", "Urgent"),
    ("Heavily overflowing wet food waste creating biohazard and blocking pedestrian access to health clinic", "Wet", "Urgent"),
    ("Decomposing animal entrails and putrid meat refuse rotting beside municipal primary school water tank", "Wet", "Urgent"),
    ("Massive organic waste heap decaying in standing drain water causing severe mosquito breeding and cholera hazard", "Wet", "Urgent"),
    ("Rotting kitchen waste and animal offal blocking main hospital emergency entry lane on Vidyanagar road", "Wet", "Urgent"),
    ("Choked open sewer overflowing with putrid food waste and human-pathogen slurry into residential basements", "Wet", "Urgent"),
    ("Dead rotting animal carcass dumped among wet garbage heap near public drinking water borewell in Old Hubli", "Wet", "Urgent"),
    ("Massive blockage of main city drainage canal due to illicit hotel food waste dumping causing flood risk", "Wet", "Urgent"),
    ("Severe public health emergency with rotting meat offal and vegetable slurry flooding public transit terminal", "Wet", "Urgent"),

    # ==================== DRY WASTE (48 samples) ====================
    # --- Dry: Low (12 samples) ---
    ("Clean flattened cardboard boxes and paper cartons tied and stacked neatly behind packaging shop", "Dry", "Low"),
    ("Empty mineral water plastic bottles and crushed aluminum soda cans in collection sack near railway station", "Dry", "Low"),
    ("Bundles of old newspapers, dry magazines and scrap paper kept near dry waste recycling point in Keshwapur", "Dry", "Low"),
    ("Clean discarded thermocol packing sheets and bubble wrap stored behind electronics showroom on Gokul road", "Dry", "Low"),
    ("Plastic milk covers and dry polythene wrappers collected inside bin at residential colony in Navanagar", "Dry", "Low"),
    ("Empty dry cardboard cartons and clean courier envelopes neatly gathered outside corporate office", "Dry", "Low"),
    ("Clean scrap metal wire, discarded steel soda tins and aluminum caps sorted in dry collection crate", "Dry", "Low"),
    ("Flattened shipping cartons and dry parcel bubble cushioning stacked neatly for dry waste vehicle", "Dry", "Low"),
    ("Clean discarded paper cups, paper plates and paper bags kept in dry recycling bin at software office", "Dry", "Low"),
    ("Empty shampoo bottles, clean cosmetic tubs and plastic container caps in dry waste bag", "Dry", "Low"),
    ("Discarded wooden packing crates and dry plywood offcuts stacked safely behind carpentry shop", "Dry", "Low"),
    ("Dry polyethylene sacks, clean packaging tape and cardboard separator sheets sorted for scrap vendor", "Dry", "Low"),

    # --- Dry: Medium (12 samples) ---
    ("Discarded packaging cartons, plastic carry bags and snack wrappers scattered across street corner in Deshpande Nagar", "Dry", "Medium"),
    ("Dry paper flyers, empty plastic cups and food containers littered after evening street festival near Court circle", "Dry", "Medium"),
    ("Empty cement bags, dry plaster wrap and plastic strapping strips left outside building construction site", "Dry", "Medium"),
    ("Discarded plastic beverage bottles and dry cardboard packaging piled along footpath near CBT bus station", "Dry", "Medium"),
    ("Commercial packaging boxes and dry polythene covers accumulating near retail godown in Amargol", "Dry", "Medium"),
    ("Scattered potato chip wrappers, plastic soda bottles and biscuit packets on public walkway near Unkal lake", "Dry", "Medium"),
    ("Large pile of empty plastic covers, torn paper bags and cardboard cartons outside wholesale market", "Dry", "Medium"),
    ("Dry plastic packaging materials, courier bags and styrofoam peanuts littering back lane in Vidyanagar", "Dry", "Medium"),
    ("Discarded plastic paint tubs, dry scrap pipes and plastic buckets piled beside residential renovation site", "Dry", "Medium"),
    ("Empty soft drink cans, dry plastic straws and used thermocol plates scattered outside community auditorium", "Dry", "Medium"),
    ("Piles of dry scrap paper, cardboard cartons and plastic bubble wrap accumulating behind commercial mall", "Dry", "Medium"),
    ("Discarded plastic tarpaulin pieces and torn dry packing covers dumped beside road divider on Gokul road", "Dry", "Medium"),

    # --- Dry: High (12 samples) ---
    ("Shattered glass alcohol bottles and jagged ceramic shards scattered across children play area in municipal park", "Dry", "High"),
    ("Large dump of combustible dry plastic crates, cardboard cartons and thermocol blocks creating fire hazard near power transformer", "Dry", "High"),
    ("Broken window glass panes and jagged plastic sheets dumped on narrow footpath causing cutting risk to pedestrians", "Dry", "High"),
    ("Large heap of dry plastic packaging and combustible scrap wire piled dangerously close to residential electrical junction", "Dry", "High"),
    ("Discarded sharp metal sheet offcuts, broken mirror glass and rusty nails scattered on pedestrian walkway", "Dry", "High"),
    ("Huge pile of shattered beer bottles and broken glass shards blocking public walking track near Unkal lake", "Dry", "High"),
    ("Large accumulation of dry cardboard cartons and foam packaging dumped against high-voltage electrical substation fence", "Dry", "High"),
    ("Broken tube glass and sharp hard plastics dumped illegally on primary school jogging track in Vidyanagar", "Dry", "High"),
    ("Large pile of dry flammable packaging materials dumped beneath high-tension power cables creating fire danger", "Dry", "High"),
    ("Dangerous jagged aluminum sheets, broken ceramics and glass bottles dumped on blind turn near Court circle", "Dry", "High"),
    ("Piles of broken glass, rusty tin cans and sharp plastic debris obstructing emergency fire hydrant access", "Dry", "High"),
    ("Heavy accumulation of combustible scrap plastic and dry packaging materials blocking residential building fire escape", "Dry", "High"),

    # --- Dry: Urgent (12 samples) ---
    ("Huge heap of discarded plastic packaging and cardboard intentionally set on fire creating thick toxic smoke across highway", "Dry", "Urgent"),
    ("Piles of dry scrap thermocol, plastic crates and flammable packaging blocking primary emergency fire exit of hospital", "Dry", "Urgent"),
    ("Shattered glass bottles, jagged metal strips and broken tiles dumped right at ambulance bay entrance of emergency hospital", "Dry", "Urgent"),
    ("Large quantity of burning plastic waste emitting choking acrid black smoke directly outside pediatric hospital ward", "Dry", "Urgent"),
    ("Illegal open dump of dry scrap tires and plastic covers set ablaze sending toxic fumes into densely populated residential colony", "Dry", "Urgent"),
    ("Combustible cardboard piles and flammable synthetic packaging catching fire beside LPG gas cylinder distribution agency", "Dry", "Urgent"),
    ("Severe hazard of shattered glass shards and sharp metal rods completely blocking busy school bus drop-off gate", "Dry", "Urgent"),
    ("Blazing plastic waste fire threatening adjacent fuel station perimeter wall on Gokul road industrial strip", "Dry", "Urgent"),
    ("Large pile of sharp broken glass and twisted metal debris blocking emergency disaster response vehicles at fire station gate", "Dry", "Urgent"),
    ("Toxic open burning of dry PVC cables and synthetic rubber scrap directly under high-voltage transmission lines", "Dry", "Urgent"),
    ("Heavy barricade of shattered industrial glass and sharp scrap metal blocking intensive care unit entrance road", "Dry", "Urgent"),
    ("Violent burning of commercial dry packaging releasing poisonous chemical fumes next to municipal maternity hospital", "Dry", "Urgent"),

    # ==================== SANITARY WASTE (48 samples) ====================
    # --- Sanitary: Low (12 samples) ---
    ("Used paper tissues and dry cotton wipes sealed inside disposal wrapper placed in personal bathroom bin", "Sanitary", "Low"),
    ("Single wrapped sanitary pad placed properly inside designated disposal container in office washroom", "Sanitary", "Low"),
    ("Discarded facial tissues and cotton earbuds packed in small paper bag awaiting domestic sanitary collection", "Sanitary", "Low"),
    ("Disposed paper hand towels and facial makeup wipes sealed in biodegradable bag inside domestic trash can", "Sanitary", "Low"),
    ("Single used baby diaper wrapped tightly in newspaper and tied in disposal bag kept ready for morning sanitary van", "Sanitary", "Low"),
    ("Disposed cotton cleansing pads and facial blotting paper kept inside closed domestic hygiene bin in Keshwapur", "Sanitary", "Low"),
    ("Discarded bathroom paper towels and dry dental floss sealed in small paper envelope in apartment flat", "Sanitary", "Low"),
    ("Properly packaged personal hygiene waste placed inside red-marked domestic bin for door-to-door collector", "Sanitary", "Low"),
    ("Sealed domestic paper packet containing discarded sanitary tissues set aside in residential collection corner", "Sanitary", "Low"),
    ("Used personal hygiene wet wipes wrapped securely inside plastic pouch awaiting sanitary waste truck", "Sanitary", "Low"),
    ("Single adult incontinence pad folded and wrapped securely in disposal newspaper packet for pickup", "Sanitary", "Low"),
    ("Domestic sanitary napkins packed cleanly in designated paper bags outside residence in Deshpande Nagar", "Sanitary", "Low"),

    # --- Sanitary: Medium (12 samples) ---
    ("Used personal hygiene wipes, discarded cotton swabs and tissue bundles placed beside dustbin in commercial complex", "Sanitary", "Medium"),
    ("Discarded baby diaper bundles wrapped in plastic cover placed beside residential collection gate in Hosur", "Sanitary", "Medium"),
    ("Domestic sanitary waste packets and personal hygiene tissues accumulated near public convenience entrance", "Sanitary", "Medium"),
    ("Used sanitary napkins wrapped in paper bags awaiting collection outside ladies hostel in Vidyanagar", "Sanitary", "Medium"),
    ("Accumulation of disposable baby diaper bags placed near community waste bin in residential layout", "Sanitary", "Medium"),
    ("Personal hygiene pads and used baby nappies enclosed in plastic carrier bags sitting beside lane corner", "Sanitary", "Medium"),
    ("Discarded adult diapers and cotton hygiene wipes bagged beside apartment waste disposal shed in Navanagar", "Sanitary", "Medium"),
    ("Used cosmetic cotton pads, wet tissues and baby wipes overflowing from small public restroom bin", "Sanitary", "Medium"),
    ("Disposed personal hygiene materials and diaper parcels placed near community collection vat in Bengeri", "Sanitary", "Medium"),
    ("Sanitary waste bundles and baby napkins kept outside commercial shopping arcade awaiting HDMC pickup", "Sanitary", "Medium"),
    ("Feminine hygiene pads sealed in polythene packs left near residential colony street light pole", "Sanitary", "Medium"),
    ("Used baby diaper packages and personal hygiene tissues piled beside residential drainage cover", "Sanitary", "Medium"),

    # --- Sanitary: High (12 samples) ---
    ("Used baby diapers and soiled sanitary napkins discarded openly in community dustbin attracting flies in Vidyanagar", "Sanitary", "High"),
    ("Unwrapped soiled sanitary pads and baby diapers scattered by stray animals near primary school playground", "Sanitary", "High"),
    ("Discarded adult incontinence diapers and soiled personal hygiene pads dumped on roadside footpath in Keshwapur", "Sanitary", "High"),
    ("Open heap of used baby diapers and menstrual hygiene waste emitting foul odor beside residential water tap", "Sanitary", "High"),
    ("Soiled sanitary napkins and baby diapers scattered along pedestrian walkway near public park in Lingaraj Nagar", "Sanitary", "High"),
    ("Uncovered pile of soiled personal hygiene pads attracting stray dogs and flies outside residential community gate", "Sanitary", "High"),
    ("Discarded baby nappies and soiled feminine hygiene products littering temple approach road in Old Hubli", "Sanitary", "High"),
    ("Open domestic sanitary waste dump with used adult diapers decomposing under rain near public bus shelter", "Sanitary", "High"),
    ("Soiled sanitary towels and used baby diapers dumped in open roadside drain causing foul biological odor", "Sanitary", "High"),
    ("Severe biological litter of unsealed sanitary pads and baby diapers scattered across residential street corner", "Sanitary", "High"),
    ("Decomposing personal sanitary waste and soiled tissues dumped illegally beside municipal school boundary", "Sanitary", "High"),
    ("Open accumulation of soiled adult diapers and sanitary napkins creating serious neighborhood health hazard", "Sanitary", "High"),

    # --- Sanitary: Urgent (12 samples) ---
    ("Soiled baby diapers and blood-stained sanitary napkins scattered across open drinking water sump in Old Hubli", "Sanitary", "Urgent"),
    ("Extensive open dump of soiled adult diapers and sanitary bio-waste clogging residential drainage line causing sewage backflow", "Sanitary", "Urgent"),
    ("Incontinence pads and bio-hazardous sanitary waste dumped directly opposite kindergarten entrance posing severe infection risk", "Sanitary", "Urgent"),
    ("Stray dogs tearing through large open pile of soiled sanitary napkins and diapers spilling biohazard onto temple pathway", "Sanitary", "Urgent"),
    ("Severe biohazard with soiled sanitary waste and baby diapers choking municipal open drinking water reservoir feeder channel", "Sanitary", "Urgent"),
    ("Blood-contaminated sanitary napkins and soiled diapers dumped directly next to hospital outpatient cafeteria entrance", "Sanitary", "Urgent"),
    ("Massive dump of decomposing sanitary napkins and infant diapers floating in open flood drain causing epidemic threat", "Sanitary", "Urgent"),
    ("Bio-hazardous sanitary waste and soiled adult diapers littering public primary healthcare vaccination center steps", "Sanitary", "Urgent"),
    ("Large pile of torn soiled sanitary diapers and biological refuse leaking fluid onto children outdoor play area", "Sanitary", "Urgent"),
    ("Soiled menstrual waste and contaminated adult diapers dumped in open municipal water fountain basin at Chennamma circle", "Sanitary", "Urgent"),
    ("Raw sanitary biohazard waste and soiled incontinence pads blocking drainage culvert causing raw sewage spill into houses", "Sanitary", "Urgent"),
    ("Severe sanitary contamination with blood-stained napkins and feces-soiled baby diapers blocking school drinking water outlet", "Sanitary", "Urgent"),

    # ==================== SPECIAL-CARE / HAZARDOUS WASTE (48 samples) ====================
    # --- Special-care: Low (12 samples) ---
    ("Single depleted AA alkaline remote battery and small dead quartz clock cell placed in e-waste drop box", "Special-care", "Low"),
    ("Empty expired eye drop plastic vial and clean empty cosmetic glass bottle kept for separate recycling", "Special-care", "Low"),
    ("Small piece of insulated copper speaker wire and dead earphone cables set aside for domestic e-waste collection", "Special-care", "Low"),
    ("Discarded dry telephone cord, broken plastic USB mouse and dead AAA battery placed in e-waste box", "Special-care", "Low"),
    ("Single dead button cell watch battery wrapped in tape and placed in specialized battery drop bin", "Special-care", "Low"),
    ("Empty glass medicine syrup bottle rinsed clean and kept with recyclable glass items in Vidyanagar", "Special-care", "Low"),
    ("Disposed smartphone plastic phone case and broken plastic earphone casing in domestic dry electronic scrap", "Special-care", "Low"),
    ("Single intact spent incandescent bulb kept in cardboard sleeve for household hazardous waste pickup", "Special-care", "Low"),
    ("Old exhausted TV remote with dry AA batteries removed set aside for municipal e-waste drive", "Special-care", "Low"),
    ("Small dried paint brush and empty dry watercolor tin stored in cardboard container for disposal", "Special-care", "Low"),
    ("Single discarded empty antiseptic plastic bottle thoroughly rinsed and stored for disposal", "Special-care", "Low"),
    ("Dead quartz battery and small piece of disconnected electronic wire sorted into special recycling carton", "Special-care", "Low"),

    # --- Special-care: Medium (12 samples) ---
    ("Old mobile phone charger cables, dead TV remote circuit boards and dry electronic accessories in cardboard box", "Special-care", "Medium"),
    ("Discarded empty household aerosol deodorant cans and empty dried water-based paint tins behind residence", "Special-care", "Medium"),
    ("Expired multivitamin tablet strips and discarded dry blister packaging in household waste bag in Keshwapur", "Special-care", "Medium"),
    ("Broken computer keyboard, dead computer mouse and discarded printer toner cartridge in office storeroom", "Special-care", "Medium"),
    ("Dried up paint buckets, empty household disinfectant bottles and rust-stiffened paintbrushes in garage", "Special-care", "Medium"),
    ("Discarded fluorescent bulb cardboard sleeves, dead laptop power adapter and old circuit boards in workshop", "Special-care", "Medium"),
    ("Empty household mosquito repellent vapor liquid bottles and aerosol bug spray cans placed beside dustbin", "Special-care", "Medium"),
    ("Expired headache tablets, cough lozenge blister packs and discarded medicine cartons outside pharmacy", "Special-care", "Medium"),
    ("Broken electronic tablet screen, old lithium phone battery casing and discarded copper power supply cords", "Special-care", "Medium"),
    ("Empty automobile oil cans and dry grease tins stored behind auto service garage awaiting collection", "Special-care", "Medium"),
    ("Discarded small UPS backup lead battery and old computer SMPS power supply unit kept outside repair shop", "Special-care", "Medium"),
    ("Old microwave circuit board, dead cooling fan motor and electronic component scrap in repair center", "Special-care", "Medium"),

    # --- Special-care: High (12 samples) ---
    ("Discarded lead-acid motorcycle battery and corroded lithium laptop battery packs dumped behind automobile garage", "Special-care", "High"),
    ("Broken fluorescent mercury tube lights and shattered CFL bulbs scattered across footpath in industrial area", "Special-care", "High"),
    ("Empty industrial thinner cans, chemical solvent drums and discarded oil filters dumped beside Gokul road culvert", "Special-care", "High"),
    ("Expired prescription antibiotic vials and glass medicine ampoules discarded in open corner near pharmacy", "Special-care", "High"),
    ("Discarded commercial battery acid jugs and rusted chemical cleaner containers lying near residential storm drain", "Special-care", "High"),
    ("Cracked vehicle battery leaking dark acid residue into gutter behind mechanical workshop in Old Hubli", "Special-care", "High"),
    ("Large pile of shattered mercury vapor lamps and broken glass electrical tubes dumped near playground perimeter", "Special-care", "High"),
    ("Discarded industrial solvent containers and flammable paint thinner drums abandoned near railway siding", "Special-care", "High"),
    ("Expired veterinary medicine bottles, glass injectable ampoules and diagnostic reagent strips dumped in open field", "Special-care", "High"),
    ("Corroded electronics scrap, broken television cathode ray tube and heavy capacitor boards dumped on open plot", "Special-care", "High"),
    ("Piles of used industrial brake fluid containers, heavy gear grease tubs and chemical solvent waste near roadside", "Special-care", "High"),
    ("Discarded clinical diagnostic test kits, expired glucose strips and used disinfectant bottles outside diagnostic lab", "Special-care", "High"),

    # --- Special-care: Urgent (12 samples) ---
    ("Used medical injection syringes, blood-filled IV tubes and contaminated surgical needles dumped behind clinic", "Special-care", "Urgent"),
    ("Corroded industrial chemical barrel leaking toxic acrid liquid onto public road near Gokul Road industrial estate", "Special-care", "Urgent"),
    ("Discarded clinical biohazard bags, blood lancets and used vaccine vials dumped in open ditch near KIMS hospital", "Special-care", "Urgent"),
    ("Leaking vehicle acid battery spilling corrosive acid onto pedestrian footpath opposite bus stand", "Special-care", "Urgent"),
    ("Dangerous toxic pesticide bottles and concentrated chemical weedkiller containers dumped openly near irrigation canal", "Special-care", "Urgent"),
    ("Massive dump of used hypodermic needles, scalpel blades and blood bags scattered near primary school gate", "Special-care", "Urgent"),
    ("Punctured drum leaking hazardous inflammable chemical solvent emitting pungent choking fumes near residential apartments", "Special-care", "Urgent"),
    ("Contaminated pathological laboratory waste, discarded specimen bottles and bio-hazardous swabs littering public road", "Special-care", "Urgent"),
    ("Severe chemical hazard with industrial acid spill dissolving roadside asphalt and emitting toxic sulfurous vapors", "Special-care", "Urgent"),
    ("Discarded chemotherapy medicine glass vials, contaminated surgical gloves and sharp needles dumped near open water well", "Special-care", "Urgent"),
    ("Leaking industrial cyanide or pesticide residue container abandoned near public cattle grazing ground in Amargol", "Special-care", "Urgent"),
    ("Exposed heap of discarded hospital bio-medical sharps, contaminated blood tubes and syringes in public park walkway", "Special-care", "Urgent")
]

def train_and_evaluate_models():
    """
    Trains and evaluates:
      1. Logistic Regression -> Waste Category Classification (Wet, Dry, Sanitary, Special-care)
      2. Random Forest Classifier -> Cleanup Priority Prediction (Low, Medium, High, Urgent)
      Includes comparative benchmarking with Gradient Boosting, Logistic Regression, and Linear SVM.
    """
    print("=" * 80)
    print(" Hubli Smart Waste AI — Machine Learning Model Training & Evaluation Engine")
    print(" Dataset: Synthetic Demonstration Corpus (192 Balanced Samples)")
    print(" Notice: Academic prototype demonstration. Not verified HDMC municipal data.")
    print("=" * 80)

    # --- DATA PREPARATION ---
    descriptions = [row[0] for row in TRAINING_DATA]
    categories = [row[1] for row in TRAINING_DATA]
    priorities = [row[2] for row in TRAINING_DATA]

    # Priority Composite Representation: Category Context + Complaint Description
    priority_inputs = [f"Category: {row[1]} | Description: {row[0]}" for row in TRAINING_DATA]

    print(f"\nCorpus Summary:")
    print(f" - Total Samples: {len(TRAINING_DATA)}")
    print(f" - Category Distribution: {dict(Counter(categories))}")
    print(f" - Priority Distribution: {dict(Counter(priorities))}")

    # =========================================================================
    # COMPONENT 1: LOGISTIC REGRESSION WASTE CATEGORY CLASSIFIER
    # =========================================================================
    print("\n" + "=" * 80)
    print("[COMPONENT 1: LOGISTIC REGRESSION — WASTE CATEGORY CLASSIFIER]")
    print("=" * 80)

    X_train_cat, X_test_cat, y_train_cat, y_test_cat = train_test_split(
        descriptions, categories, test_size=0.20, random_state=42, stratify=categories
    )

    cat_pipeline = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, lowercase=True)),
        ("clf", LogisticRegression(C=2.0, max_iter=1000, random_state=42))
    ])

    # 5-Fold Stratified Cross-Validation strictly on training fold (no data leakage)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    cat_cv = cross_validate(
        cat_pipeline, X_train_cat, y_train_cat, cv=skf,
        scoring=["accuracy", "f1_macro", "balanced_accuracy"]
    )

    cat_pipeline.fit(X_train_cat, y_train_cat)
    cat_preds = cat_pipeline.predict(X_test_cat)

    cat_acc = accuracy_score(y_test_cat, cat_preds)
    cat_bal_acc = balanced_accuracy_score(y_test_cat, cat_preds)
    cat_f1_macro = f1_score(y_test_cat, cat_preds, average="macro")

    print(f"5-Fold Stratified CV:")
    print(f" -> CV Accuracy:          {np.mean(cat_cv['test_accuracy']) * 100:.1f}%")
    print(f" -> CV Balanced Accuracy: {np.mean(cat_cv['test_balanced_accuracy']) * 100:.1f}%")
    print(f" -> CV Macro F1-Score:    {np.mean(cat_cv['test_f1_macro']) * 100:.1f}%")
    print(f"\nHeld-Out Test Evaluation (20% Split, {len(X_test_cat)} Samples):")
    print(f" -> Hold-Out Test Accuracy:          {cat_acc * 100:.1f}%")
    print(f" -> Hold-Out Test Balanced Accuracy: {cat_bal_acc * 100:.1f}%")
    print(f" -> Hold-Out Test Macro F1-Score:    {cat_f1_macro * 100:.1f}%")

    cat_classes = sorted(list(set(categories)))
    print("\nCategory Classification Report:")
    print(classification_report(y_test_cat, cat_preds, target_names=cat_classes, zero_division=0))
    print("Confusion Matrix:")
    print(confusion_matrix(y_test_cat, cat_preds, labels=cat_classes))

    # Re-fit category model on full dataset for maximum production vocabulary coverage
    cat_pipeline.fit(descriptions, categories)

    # =========================================================================
    # COMPONENT 2: ALGORITHM BENCHMARK & RANDOM FOREST PRIORITY CLASSIFIER
    # =========================================================================
    print("\n" + "=" * 80)
    print("[COMPONENT 2: CLEANUP PRIORITY PREDICTION — ALGORITHM BENCHMARK & EVALUATION]")
    print("=" * 80)

    X_train_pri, X_test_pri, y_train_pri, y_test_pri = train_test_split(
        priority_inputs, priorities, test_size=0.20, random_state=42, stratify=priorities
    )

    candidates = {
        "Random Forest Classifier (150 trees, balanced)": (
            Pipeline([
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=150, sublinear_tf=True, lowercase=True)),
                ("clf", RandomForestClassifier(n_estimators=150, max_features="sqrt", min_samples_split=3, class_weight="balanced", random_state=42))
            ])
        ),
        "Gradient Boosting Classifier (100 trees)": (
            Pipeline([
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=150, sublinear_tf=True, lowercase=True)),
                ("clf", GradientBoostingClassifier(n_estimators=100, learning_rate=0.1, max_depth=4, random_state=42))
            ])
        ),
        "Multinomial Logistic Regression (C=2.5, balanced)": (
            Pipeline([
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, lowercase=True)),
                ("clf", LogisticRegression(C=2.5, max_iter=1000, class_weight="balanced", random_state=42))
            ])
        ),
        "Calibrated Linear SVM (Balanced)": (
            Pipeline([
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, lowercase=True)),
                ("clf", CalibratedClassifierCV(LinearSVC(C=1.0, class_weight="balanced", random_state=42, max_iter=2000)))
            ])
        )
    }

    benchmark_summary = {}
    print(f"\nEvaluating Candidate Algorithms on Training Folds (5-Fold Stratified CV, No Test Leakage):")
    print(f"{'-'*80}")
    print(f"{'Algorithm':<45} | {'CV Macro F1':<12} | {'CV Bal Acc':<11} | {'Holdout Acc':<11}")
    print(f"{'-'*80}")

    pri_classes = ["Low", "Medium", "High", "Urgent"]

    for name, pipe in candidates.items():
        # Stratified CV strictly on training fold
        cv_res = cross_validate(
            pipe, X_train_pri, y_train_pri, cv=skf,
            scoring=["accuracy", "f1_macro", "balanced_accuracy"]
        )

        # Fit on training set and evaluate on test set
        pipe.fit(X_train_pri, y_train_pri)
        preds = pipe.predict(X_test_pri)

        acc = accuracy_score(y_test_pri, preds)
        bal_acc = balanced_accuracy_score(y_test_pri, preds)
        f1_m = f1_score(y_test_pri, preds, average="macro")

        benchmark_summary[name] = {
            "cv_macro_f1": np.mean(cv_res["test_f1_macro"]) * 100,
            "cv_bal_acc": np.mean(cv_res["test_balanced_accuracy"]) * 100,
            "test_acc": acc * 100,
            "test_bal_acc": bal_acc * 100,
            "test_macro_f1": f1_m * 100,
            "pipeline": pipe,
            "preds": preds
        }

        print(f"{name:<45} | {benchmark_summary[name]['cv_macro_f1']:>10.1f}% | {benchmark_summary[name]['cv_bal_acc']:>9.1f}% | {benchmark_summary[name]['test_acc']:>9.1f}%")

    print(f"{'-'*80}")

    # Focused Evaluation on Random Forest Classifier (Project Requirement)
    rf_pipe = benchmark_summary["Random Forest Classifier (150 trees, balanced)"]["pipeline"]
    rf_preds = benchmark_summary["Random Forest Classifier (150 trees, balanced)"]["preds"]
    rf_acc = benchmark_summary["Random Forest Classifier (150 trees, balanced)"]["test_acc"]
    rf_bal_acc = benchmark_summary["Random Forest Classifier (150 trees, balanced)"]["test_bal_acc"]
    rf_macro_f1 = benchmark_summary["Random Forest Classifier (150 trees, balanced)"]["test_macro_f1"]

    print(f"\n[SELECTED DEPLOYMENT MODEL: RANDOM FOREST CLEANUP PRIORITY PREDICTOR]")
    print(f" -> Hold-Out Test Accuracy:          {rf_acc:.1f}%")
    print(f" -> Hold-Out Test Balanced Accuracy: {rf_bal_acc:.1f}%")
    print(f" -> Hold-Out Test Macro F1-Score:    {rf_macro_f1:.1f}%")
    print("\nRandom Forest Classification Report (Precision, Recall, F1-Score):")
    print(classification_report(y_test_pri, rf_preds, target_names=pri_classes, zero_division=0))
    print("Confusion Matrix:")
    print(confusion_matrix(y_test_pri, rf_preds, labels=pri_classes))

    # Re-fit Random Forest on all data for deployment
    rf_pipe.fit(priority_inputs, priorities)

    # =========================================================================
    # SERIALIZATION & SAVE
    # =========================================================================
    current_dir = os.path.dirname(os.path.abspath(__file__))
    cat_model_path = os.path.join(current_dir, "category_model.pkl")
    pri_model_path = os.path.join(current_dir, "priority_model.pkl")
    legacy_bundle_path = os.path.join(current_dir, "waste_classifier_model.pkl")

    joblib.dump(cat_pipeline, cat_model_path)
    joblib.dump(rf_pipe, pri_model_path)

    # Save legacy bundle for full backward compatibility
    legacy_bundle = {
        "category_model": cat_pipeline,
        "priority_model": rf_pipe,
        "dataset_type": "Synthetic Demonstration Data (192 records)",
        "notice": "Trained on synthetic demonstration data for academic prototype testing. Not verified HDMC data.",
        "category_accuracy": round(cat_acc * 100, 1),
        "priority_accuracy": round(rf_acc, 1)
    }
    joblib.dump(legacy_bundle, legacy_bundle_path)

    print("\n" + "=" * 80)
    print(f" Models Successfully Serialized & Saved:")
    print(f" 1. Category Model (Logistic Regression)  -> {cat_model_path}")
    print(f" 2. Priority Model (Random Forest)        -> {pri_model_path}")
    print(f" 3. Unified Legacy Bundle                 -> {legacy_bundle_path}")
    print("=" * 80)
    print("Academic Notice: Prototype demo only. Not verified for official HDMC municipal deployment.\n")

    return {
        "category_accuracy": round(cat_acc * 100, 1),
        "category_macro_f1": round(cat_f1_macro * 100, 1),
        "priority_accuracy": round(rf_acc, 1),
        "priority_macro_f1": round(rf_macro_f1, 1),
        "priority_balanced_accuracy": round(rf_bal_acc, 1),
        "benchmark": {
            name: {
                "cv_macro_f1": round(data["cv_macro_f1"], 1),
                "cv_bal_acc": round(data["cv_bal_acc"], 1),
                "test_acc": round(data["test_acc"], 1),
                "test_bal_acc": round(data["test_bal_acc"], 1),
                "test_macro_f1": round(data["test_macro_f1"], 1)
            }
            for name, data in benchmark_summary.items()
        }
    }

if __name__ == "__main__":
    train_and_evaluate_models()
