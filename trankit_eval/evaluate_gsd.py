import os
import argparse
import conll18_ud_eval

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verbose", "-v", default=False, action="store_true", help="Print all metrics.")
    parser.add_argument("--counts", "-c", default=False, action="store_true", help="Print raw counts.")
    parser.add_argument("--gold", default='combined_gold.conllu', help="Path to gold CoNLL-U file.")
    parser.add_argument("--system", default='combined_pred.conllu', help="Path to system CoNLL-U file.")
    args = parser.parse_args()

    output_dir = os.path.dirname(__file__)
    gold_path = os.path.join(output_dir, args.gold)
    pred_path = os.path.join(output_dir, args.system)

    if not os.path.exists(gold_path):
        print(f"Error: Gold file not found at {gold_path}. Run 'make parse' first.")
        return
    if not os.path.exists(pred_path):
        print(f"Error: Prediction file not found at {pred_path}. Run 'make parse' first.")
        return

    print(f"Running evaluation on {args.system} against {args.gold}...")
    gold_ud = conll18_ud_eval.load_conllu_file(gold_path)
    system_ud = conll18_ud_eval.load_conllu_file(pred_path)
    
    try:
        evaluation = conll18_ud_eval.evaluate(gold_ud, system_ud)
        
        print("\nEvaluation Results:")
        if not args.verbose and not args.counts:
            print("LAS F1 Score: {:.2f}".format(100 * evaluation["LAS"].f1))
            print("MLAS Score: {:.2f}".format(100 * evaluation["MLAS"].f1))
            print("BLEX Score: {:.2f}".format(100 * evaluation["BLEX"].f1))
        else:
            if args.counts:
                print("Metric     | Correct   |      Gold | Predicted | Aligned")
            else:
                print("Metric     | Precision |    Recall |  F1 Score | AligndAcc")
            print("-----------+-----------+-----------+-----------+-----------")
            for metric in ["Tokens", "Sentences", "Words", "UPOS", "XPOS", "UFeats", "AllTags", "Lemmas", "UAS", "LAS", "CLAS", "MLAS", "BLEX"]:
                score = evaluation[metric]
                if args.counts:
                    print("{:11}|{:10} |{:10} |{:10} |{:10}".format(
                        metric,
                        score.correct,
                        score.gold_total,
                        score.system_total,
                        score.aligned_total or (score.correct if metric == "Words" else "")
                    ))
                else:
                    print("{:11}|{:10.2f} |{:10.2f} |{:10.2f} |{}".format(
                        metric,
                        100 * score.precision,
                        100 * score.recall,
                        100 * score.f1,
                        "{:10.2f}".format(100 * score.aligned_accuracy) if score.aligned_accuracy is not None else ""
                    ))
    except Exception as e:
        print(f"Error during evaluation: {e}")

if __name__ == "__main__":
    main()
