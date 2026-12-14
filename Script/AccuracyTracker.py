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
    self.total += 1 #counter is incremented
    if normalize_label(pred_label) == normalize_label(true_label): #if the predicted label is equal to the true label, then uptick the number correct.
        self.correct += 1


#Accuracy returns a percentage of how many of the total count were correct
def accuracy(self): 
    return (self.correct / self.total) if self.total else 0.0