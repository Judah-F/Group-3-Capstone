#this is a normalize label
def normalize_label(label):
    """Convert SST-2 integers and DistilBERT string labels into one shared format."""
    if isinstance(label, str):
        label = label.strip().upper() #strips unneeded spaces and converts to uppercase

#mapping is a python dictionary. It serves as essentially
#  a lookup table. Each key on the left side of a : is a possible raw format from SST-2 or distilbert

    mapping = {
        1: "positive",
        "1": "positive",
        "POSITIVE": "positive",
        "LABEL_1": "positive",
        0: "negative",
        "0": "negative",
        "NEGATIVE": "negative",
        "LABEL_0": "negative",
    }
    if label not in mapping:
        raise ValueError(f"Unrecognized label: {label!r}")
 
    return mapping.get(label) #searches the dictionary for a key matching label and returns only its paired value.

# This class is a accuracy tracker for our SST2 script. The purpose of this class is to house the logic for tracking distilbert's accuracy
#
#
#

#Accuracy tracker constructor. Initializes the number of correct instances and the total instances as 0
class AccuracyTracker: 
    def __init__(self):
        self.correct = 0 
        self.total = 0

#record 
# pred label is what DistilBERT has predicted, while true_label is the actual true answer from SST-2 dataset
# Note: in this context normalize means
#  converting different representations of the same answer into one standard format before comparing them

    def record(self, pred_label, true_label):
        pred = normalize_label(pred_label)
        true = normalize_label(true_label)
        self.total += 1  # only increments if both labels are valid
        if pred == true:
            self.correct += 1


#Accuracy returns a percentage of how many of the total count were correct
    def accuracy(self): 
        return (self.correct / self.total) if self.total else 0.0